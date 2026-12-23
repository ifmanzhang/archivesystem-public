#include <cuda_runtime.h>
#include <windows.h>

extern "C" {
#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>
#include <libavutil/hwcontext.h>
#include <libavutil/imgutils.h>
#include <libavutil/opt.h>
#include <libswscale/swscale.h>
}

#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cmath>
#include <cctype>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <exception>
#include <fstream>
#include <iostream>
#include <memory>
#include <mutex>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

struct Job {
  std::string source_path;
  std::string target_path;
  std::string lut_path;
  std::string ffmpeg_path = "ffmpeg";
  int input_width = 0;
  int input_height = 0;
  int output_height = 720;
  double fps = 25.0;
  int batch_size = 4;
  int pipeline_depth = 2;
  int encoder_pool_frames = 0;
  bool zero_copy = false;
};

struct Lut {
  int size = 0;
  std::vector<float> values; // layout [r][g][b][rgb]
};

static void fail(const std::string &message) {
  std::cout << "{\"event\":\"failed\",\"error\":\"" << message << "\"}" << std::endl;
  std::exit(1);
}

static std::string read_file(const std::string &path) {
  std::ifstream in(path, std::ios::binary);
  if (!in) throw std::runtime_error("cannot open job file");
  std::ostringstream ss;
  ss << in.rdbuf();
  return ss.str();
}

static std::string unescape_json(const std::string &value) {
  std::string out;
  out.reserve(value.size());
  for (size_t i = 0; i < value.size(); ++i) {
    if (value[i] == '\\' && i + 1 < value.size()) {
      char c = value[++i];
      if (c == '\\' || c == '"' || c == '/') out.push_back(c);
      else if (c == 'n') out.push_back('\n');
      else if (c == 'r') out.push_back('\r');
      else if (c == 't') out.push_back('\t');
      else out.push_back(c);
    } else {
      out.push_back(value[i]);
    }
  }
  return out;
}

static std::string json_string(const std::string &json, const std::string &key, const std::string &fallback = "") {
  std::string needle = "\"" + key + "\"";
  size_t pos = json.find(needle);
  if (pos == std::string::npos) return fallback;
  pos = json.find(':', pos);
  if (pos == std::string::npos) return fallback;
  pos = json.find('"', pos);
  if (pos == std::string::npos) return fallback;
  std::string raw;
  bool escape = false;
  for (size_t i = pos + 1; i < json.size(); ++i) {
    char c = json[i];
    if (escape) {
      raw.push_back('\\');
      raw.push_back(c);
      escape = false;
      continue;
    }
    if (c == '\\') {
      escape = true;
      continue;
    }
    if (c == '"') return unescape_json(raw);
    raw.push_back(c);
  }
  return fallback;
}

static double json_number(const std::string &json, const std::string &key, double fallback = 0.0) {
  std::string needle = "\"" + key + "\"";
  size_t pos = json.find(needle);
  if (pos == std::string::npos) return fallback;
  pos = json.find(':', pos);
  if (pos == std::string::npos) return fallback;
  ++pos;
  while (pos < json.size() && std::isspace(static_cast<unsigned char>(json[pos]))) ++pos;
  size_t end = pos;
  while (end < json.size() && (std::isdigit(static_cast<unsigned char>(json[end])) || json[end] == '.' || json[end] == '-')) ++end;
  try {
    return std::stod(json.substr(pos, end - pos));
  } catch (...) {
    return fallback;
  }
}

static bool truthy_env(const char *value) {
  if (!value) return false;
  std::string normalized(value);
  std::transform(normalized.begin(), normalized.end(), normalized.begin(), [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
  return normalized == "1" || normalized == "true" || normalized == "yes" || normalized == "on";
}

static Job parse_job(const std::string &path) {
  std::string json = read_file(path);
  Job job;
  job.source_path = json_string(json, "source_path");
  job.target_path = json_string(json, "target_path");
  job.lut_path = json_string(json, "lut_path");
  job.ffmpeg_path = json_string(json, "ffmpeg_path", "ffmpeg");
  job.input_width = static_cast<int>(json_number(json, "input_width"));
  job.input_height = static_cast<int>(json_number(json, "input_height"));
  job.output_height = static_cast<int>(json_number(json, "output_height", 720));
  job.fps = json_number(json, "fps", 25.0);
  job.batch_size = static_cast<int>(json_number(json, "batch_size", 4));
  job.batch_size = std::max(1, std::min(16, job.batch_size));
  job.pipeline_depth = static_cast<int>(json_number(json, "pipeline_depth", 2));
  job.pipeline_depth = std::max(1, std::min(4, job.pipeline_depth));
  job.encoder_pool_frames = static_cast<int>(json_number(json, "encoder_pool_frames", 0));
  job.encoder_pool_frames = std::max(0, std::min(64, job.encoder_pool_frames));
  job.zero_copy = json_number(json, "zero_copy", truthy_env(std::getenv("ARCHIVE_VIDEO_ZERO_COPY")) ? 1.0 : 0.0) != 0.0;
  if (job.source_path.empty() || job.target_path.empty() || job.lut_path.empty()) throw std::runtime_error("missing source/target/lut path");
  if (job.input_width <= 0 || job.input_height <= 0) throw std::runtime_error("invalid dimensions");
  return job;
}

static Lut read_lut(const std::string &path) {
  std::ifstream in(path);
  if (!in) throw std::runtime_error("cannot open LUT");
  int size = 0;
  std::vector<float> raw;
  std::string line;
  while (std::getline(in, line)) {
    if (line.empty() || line[0] == '#') continue;
    std::istringstream ss(line);
    std::string first;
    ss >> first;
    if (first == "TITLE") continue;
    if (first == "LUT_3D_SIZE") {
      ss >> size;
      continue;
    }
    if (first == "DOMAIN_MIN" || first == "DOMAIN_MAX") continue;
    try {
      float r = std::stof(first);
      float g, b;
      ss >> g >> b;
      raw.push_back(r);
      raw.push_back(g);
      raw.push_back(b);
    } catch (...) {
      continue;
    }
  }
  if (size <= 1) throw std::runtime_error("invalid LUT size");
  int expected = size * size * size * 3;
  if (static_cast<int>(raw.size()) < expected) throw std::runtime_error("incomplete LUT");
  Lut lut;
  lut.size = size;
  lut.values.resize(expected);
  int index = 0;
  for (int b = 0; b < size; ++b) {
    for (int g = 0; g < size; ++g) {
      for (int r = 0; r < size; ++r) {
        int dst = ((r * size + g) * size + b) * 3;
        lut.values[dst + 0] = raw[index++];
        lut.values[dst + 1] = raw[index++];
        lut.values[dst + 2] = raw[index++];
      }
    }
  }
  return lut;
}

static std::wstring widen(const std::string &s) {
  int len = MultiByteToWideChar(CP_UTF8, 0, s.c_str(), -1, nullptr, 0);
  std::wstring out(len, L'\0');
  MultiByteToWideChar(CP_UTF8, 0, s.c_str(), -1, out.data(), len);
  if (!out.empty() && out.back() == L'\0') out.pop_back();
  return out;
}

static std::string json_escape_text(const std::string &value) {
  std::string out;
  out.reserve(value.size());
  for (char c : value) {
    if (c == '\\') out += "\\\\";
    else if (c == '"') out += "\\\"";
    else if (c == '\n') out += "\\n";
    else if (c == '\r') out += "\\r";
    else if (c == '\t') out += "\\t";
    else out.push_back(c);
  }
  return out;
}

__device__ static float clamp01(float v) { return fminf(1.0f, fmaxf(0.0f, v)); }

__device__ static float3 lut_sample(const float *lut, int size, float r, float g, float b) {
  r = clamp01(r) * (size - 1);
  g = clamp01(g) * (size - 1);
  b = clamp01(b) * (size - 1);
  int r0 = static_cast<int>(floorf(r)), g0 = static_cast<int>(floorf(g)), b0 = static_cast<int>(floorf(b));
  int r1 = min(r0 + 1, size - 1), g1 = min(g0 + 1, size - 1), b1 = min(b0 + 1, size - 1);
  float fr = r - r0, fg = g - g0, fb = b - b0;
  auto get = [&](int rr, int gg, int bb) {
    int idx = ((rr * size + gg) * size + bb) * 3;
    return make_float3(lut[idx], lut[idx + 1], lut[idx + 2]);
  };
  float3 c000 = get(r0, g0, b0), c100 = get(r1, g0, b0), c010 = get(r0, g1, b0), c110 = get(r1, g1, b0);
  float3 c001 = get(r0, g0, b1), c101 = get(r1, g0, b1), c011 = get(r0, g1, b1), c111 = get(r1, g1, b1);
  auto mix = [](float3 a, float3 c, float t) {
    return make_float3(a.x * (1 - t) + c.x * t, a.y * (1 - t) + c.y * t, a.z * (1 - t) + c.z * t);
  };
  float3 c00 = mix(c000, c100, fr), c10 = mix(c010, c110, fr), c01 = mix(c001, c101, fr), c11 = mix(c011, c111, fr);
  return mix(mix(c00, c10, fg), mix(c01, c11, fg), fb);
}

__global__ static void convert_kernel_planes(const uint16_t *y_plane, const uint16_t *u_plane, const uint16_t *v_plane,
                                             uint8_t *out, const float *lut, int lut_size,
                                             int in_w, int in_h, int out_w, int out_h, int batch,
                                             size_t y_frame_stride, size_t uv_frame_stride,
                                             size_t y_pitch, size_t uv_pitch) {
  int x = blockIdx.x * blockDim.x + threadIdx.x;
  int y = blockIdx.y * blockDim.y + threadIdx.y;
  int f = blockIdx.z;
  if (x >= out_w || y >= out_h || f >= batch) return;
  int in_x = min(in_w - 1, static_cast<int>((x + 0.5f) * in_w / out_w));
  int in_y = min(in_h - 1, static_cast<int>((y + 0.5f) * in_h / out_h));
  const uint16_t *y_base = y_plane + static_cast<size_t>(f) * y_frame_stride;
  const uint16_t *u_base = u_plane + static_cast<size_t>(f) * uv_frame_stride;
  const uint16_t *v_base = v_plane + static_cast<size_t>(f) * uv_frame_stride;
  float yy = y_base[static_cast<size_t>(in_y) * y_pitch + in_x] / 1023.0f;
  size_t uv_idx = static_cast<size_t>(in_y) * uv_pitch + (in_x / 2);
  float uu = u_base[uv_idx] / 1023.0f - 0.5f;
  float vv = v_base[uv_idx] / 1023.0f - 0.5f;
  float r = clamp01(yy + 1.5748f * vv);
  float g = clamp01(yy - 0.1873f * uu - 0.4681f * vv);
  float b = clamp01(yy + 1.8556f * uu);
  float3 rgb = lut_sample(lut, lut_size, r, g, b);
  float y_out = clamp01(0.2126f * rgb.x + 0.7152f * rgb.y + 0.0722f * rgb.z);
  size_t frame_nv12 = out_w * out_h * 3 / 2;
  uint8_t *dst = out + f * frame_nv12;
  dst[y * out_w + x] = static_cast<uint8_t>(y_out * 255.0f + 0.5f);
  if ((x % 2 == 0) && (y % 2 == 0)) {
    float u_out = clamp01((rgb.z - y_out) / 1.8556f + 0.5f);
    float v_out = clamp01((rgb.x - y_out) / 1.5748f + 0.5f);
    size_t uv_offset = out_w * out_h + (y / 2) * out_w + x;
    dst[uv_offset] = static_cast<uint8_t>(u_out * 255.0f + 0.5f);
    dst[uv_offset + 1] = static_cast<uint8_t>(v_out * 255.0f + 0.5f);
  }
}

static std::string av_error(int err) {
  char buffer[AV_ERROR_MAX_STRING_SIZE] = {0};
  av_strerror(err, buffer, sizeof(buffer));
  return std::string(buffer);
}

static AVPixelFormat find_pixel_format(const AVCodec *codec, AVPixelFormat desired) {
  if (!codec->pix_fmts) return desired;
  for (const AVPixelFormat *fmt = codec->pix_fmts; *fmt != AV_PIX_FMT_NONE; ++fmt) {
    if (*fmt == desired) return desired;
  }
  return codec->pix_fmts[0];
}

class LibavDecoder {
 public:
  explicit LibavDecoder(const Job &job) {
    int rc = avformat_open_input(&format_, job.source_path.c_str(), nullptr, nullptr);
    if (rc < 0) throw std::runtime_error("avformat_open_input failed: " + av_error(rc));
    rc = avformat_find_stream_info(format_, nullptr);
    if (rc < 0) throw std::runtime_error("avformat_find_stream_info failed: " + av_error(rc));
    rc = av_find_best_stream(format_, AVMEDIA_TYPE_VIDEO, -1, -1, nullptr, 0);
    if (rc < 0) throw std::runtime_error("no video stream found");
    stream_index_ = rc;
    AVStream *stream = format_->streams[stream_index_];
    const AVCodec *codec = avcodec_find_decoder(stream->codecpar->codec_id);
    if (!codec) throw std::runtime_error("decoder not found");
    codec_ = avcodec_alloc_context3(codec);
    if (!codec_) throw std::runtime_error("avcodec_alloc_context3 failed");
    rc = avcodec_parameters_to_context(codec_, stream->codecpar);
    if (rc < 0) throw std::runtime_error("avcodec_parameters_to_context failed: " + av_error(rc));
    codec_->thread_count = 0;
    codec_->thread_type = FF_THREAD_FRAME;
    rc = avcodec_open2(codec_, codec, nullptr);
    if (rc < 0) throw std::runtime_error("avcodec_open2 decoder failed: " + av_error(rc));
    frame_ = av_frame_alloc();
    converted_ = av_frame_alloc();
    packet_ = av_packet_alloc();
    if (!frame_ || !converted_ || !packet_) throw std::runtime_error("decoder allocation failed");
    converted_->format = AV_PIX_FMT_YUV422P10LE;
    converted_->width = codec_->width;
    converted_->height = codec_->height;
    rc = av_frame_get_buffer(converted_, 64);
    if (rc < 0) throw std::runtime_error("av_frame_get_buffer convert failed: " + av_error(rc));
    if (codec_->pix_fmt != AV_PIX_FMT_YUV422P10LE) {
      sws_ = sws_getContext(
          codec_->width, codec_->height, codec_->pix_fmt,
          codec_->width, codec_->height, AV_PIX_FMT_YUV422P10LE,
          SWS_FAST_BILINEAR, nullptr, nullptr, nullptr);
      if (!sws_) throw std::runtime_error("sws_getContext failed");
    }
  }

  ~LibavDecoder() {
    if (sws_) sws_freeContext(sws_);
    av_packet_free(&packet_);
    av_frame_free(&frame_);
    av_frame_free(&converted_);
    avcodec_free_context(&codec_);
    avformat_close_input(&format_);
  }

  bool read_frame_into(AVFrame *out) {
    av_frame_unref(out);
    while (true) {
      int rc = avcodec_receive_frame(codec_, frame_);
      if (rc == 0) {
        AVFrame *src = frame_;
        if (sws_) {
          rc = av_frame_make_writable(converted_);
          if (rc < 0) throw std::runtime_error("converted frame not writable: " + av_error(rc));
          sws_scale(sws_, frame_->data, frame_->linesize, 0, codec_->height, converted_->data, converted_->linesize);
          src = converted_;
        }
        rc = av_frame_ref(out, src);
        av_frame_unref(frame_);
        if (rc < 0) throw std::runtime_error("av_frame_ref decoded frame failed: " + av_error(rc));
        return true;
      }
      if (rc == AVERROR_EOF) return false;
      if (rc != AVERROR(EAGAIN)) throw std::runtime_error("avcodec_receive_frame failed: " + av_error(rc));
      rc = av_read_frame(format_, packet_);
      if (rc == AVERROR_EOF) {
        avcodec_send_packet(codec_, nullptr);
        continue;
      }
      if (rc < 0) throw std::runtime_error("av_read_frame failed: " + av_error(rc));
      if (packet_->stream_index == stream_index_) {
        rc = avcodec_send_packet(codec_, packet_);
        av_packet_unref(packet_);
        if (rc < 0 && rc != AVERROR(EAGAIN)) throw std::runtime_error("avcodec_send_packet failed: " + av_error(rc));
      } else {
        av_packet_unref(packet_);
      }
    }
  }

 private:
  AVFormatContext *format_ = nullptr;
  AVCodecContext *codec_ = nullptr;
  AVPacket *packet_ = nullptr;
  AVFrame *frame_ = nullptr;
  AVFrame *converted_ = nullptr;
  SwsContext *sws_ = nullptr;
  int stream_index_ = -1;
};

class LibavNvencEncoder {
 public:
  LibavNvencEncoder(const Job &job, int width, int height) {
    path_ = job.target_path + ".tmp.mp4";
    int rc = avformat_alloc_output_context2(&format_, nullptr, nullptr, path_.c_str());
    if (rc < 0 || !format_) throw std::runtime_error("avformat_alloc_output_context2 failed: " + av_error(rc));
    const AVCodec *codec = avcodec_find_encoder_by_name("h264_nvenc");
    if (!codec) throw std::runtime_error("h264_nvenc encoder not found");
    stream_ = avformat_new_stream(format_, nullptr);
    if (!stream_) throw std::runtime_error("avformat_new_stream failed");
    codec_ = avcodec_alloc_context3(codec);
    if (!codec_) throw std::runtime_error("avcodec_alloc_context3 encoder failed");
    AVRational fps = av_d2q(job.fps > 0 ? job.fps : 25.0, 100000);
    codec_->codec_id = codec->id;
    codec_->codec_type = AVMEDIA_TYPE_VIDEO;
    codec_->width = width;
    codec_->height = height;
    codec_->pix_fmt = find_pixel_format(codec, AV_PIX_FMT_NV12);
    codec_->time_base = av_inv_q(fps);
    codec_->framerate = fps;
    codec_->gop_size = 60;
    codec_->max_b_frames = 0;
    codec_->bit_rate = 12000000;
    if (format_->oformat->flags & AVFMT_GLOBALHEADER) codec_->flags |= AV_CODEC_FLAG_GLOBAL_HEADER;
    av_opt_set(codec_->priv_data, "preset", "p4", 0);
    av_opt_set(codec_->priv_data, "tune", "hq", 0);
    rc = avcodec_open2(codec_, codec, nullptr);
    if (rc < 0) throw std::runtime_error("avcodec_open2 h264_nvenc failed: " + av_error(rc));
    rc = avcodec_parameters_from_context(stream_->codecpar, codec_);
    if (rc < 0) throw std::runtime_error("avcodec_parameters_from_context failed: " + av_error(rc));
    stream_->time_base = codec_->time_base;
    if (!(format_->oformat->flags & AVFMT_NOFILE)) {
      rc = avio_open(&format_->pb, path_.c_str(), AVIO_FLAG_WRITE);
      if (rc < 0) throw std::runtime_error("avio_open failed: " + av_error(rc));
    }
    AVDictionary *mux_opts = nullptr;
    av_dict_set(&mux_opts, "movflags", "+faststart", 0);
    rc = avformat_write_header(format_, &mux_opts);
    av_dict_free(&mux_opts);
    if (rc < 0) throw std::runtime_error("avformat_write_header failed: " + av_error(rc));
    frame_ = av_frame_alloc();
    packet_ = av_packet_alloc();
    if (!frame_ || !packet_) throw std::runtime_error("encoder frame allocation failed");
    frame_->format = codec_->pix_fmt;
    frame_->width = width;
    frame_->height = height;
    rc = av_frame_get_buffer(frame_, 64);
    if (rc < 0) throw std::runtime_error("av_frame_get_buffer encoder failed: " + av_error(rc));
  }

  ~LibavNvencEncoder() {
    av_packet_free(&packet_);
    av_frame_free(&frame_);
    avcodec_free_context(&codec_);
    if (format_) {
      if (!(format_->oformat->flags & AVFMT_NOFILE) && format_->pb) avio_closep(&format_->pb);
      avformat_free_context(format_);
    }
  }

  void write_nv12_batch(const uint8_t *data, int frame_count) {
    size_t frame_bytes = static_cast<size_t>(codec_->width) * codec_->height * 3 / 2;
    for (int i = 0; i < frame_count; ++i) {
      write_one(data + i * frame_bytes);
    }
  }

  void finish() {
    encode(nullptr);
    int rc = av_write_trailer(format_);
    if (rc < 0) throw std::runtime_error("av_write_trailer failed: " + av_error(rc));
    if (!(format_->oformat->flags & AVFMT_NOFILE) && format_->pb) avio_closep(&format_->pb);
  }

 private:
  void write_one(const uint8_t *data) {
    int rc = av_frame_make_writable(frame_);
    if (rc < 0) throw std::runtime_error("encoder frame not writable: " + av_error(rc));
    int width = codec_->width;
    int height = codec_->height;
    for (int y = 0; y < height; ++y) {
      std::memcpy(frame_->data[0] + y * frame_->linesize[0], data + y * width, width);
    }
    const uint8_t *uv = data + width * height;
    for (int y = 0; y < height / 2; ++y) {
      std::memcpy(frame_->data[1] + y * frame_->linesize[1], uv + y * width, width);
    }
    frame_->pts = pts_++;
    encode(frame_);
  }

  void encode(AVFrame *frame) {
    int rc = avcodec_send_frame(codec_, frame);
    if (rc < 0) throw std::runtime_error("avcodec_send_frame failed: " + av_error(rc));
    while (true) {
      rc = avcodec_receive_packet(codec_, packet_);
      if (rc == AVERROR(EAGAIN) || rc == AVERROR_EOF) break;
      if (rc < 0) throw std::runtime_error("avcodec_receive_packet failed: " + av_error(rc));
      av_packet_rescale_ts(packet_, codec_->time_base, stream_->time_base);
      packet_->stream_index = stream_->index;
      rc = av_interleaved_write_frame(format_, packet_);
      av_packet_unref(packet_);
      if (rc < 0) throw std::runtime_error("av_interleaved_write_frame failed: " + av_error(rc));
    }
  }

  std::string path_;
  AVFormatContext *format_ = nullptr;
  AVCodecContext *codec_ = nullptr;
  AVStream *stream_ = nullptr;
  AVFrame *frame_ = nullptr;
  AVPacket *packet_ = nullptr;
  int64_t pts_ = 0;
};

class LibavCudaNvencEncoder {
 public:
  LibavCudaNvencEncoder(const Job &job, int width, int height, int pool_size) {
    path_ = job.target_path + ".tmp.mp4";
    int rc = avformat_alloc_output_context2(&format_, nullptr, nullptr, path_.c_str());
    if (rc < 0 || !format_) throw std::runtime_error("avformat_alloc_output_context2 failed: " + av_error(rc));
    const AVCodec *codec = avcodec_find_encoder_by_name("h264_nvenc");
    if (!codec) throw std::runtime_error("h264_nvenc encoder not found");
    stream_ = avformat_new_stream(format_, nullptr);
    if (!stream_) throw std::runtime_error("avformat_new_stream failed");
    codec_ = avcodec_alloc_context3(codec);
    if (!codec_) throw std::runtime_error("avcodec_alloc_context3 cuda encoder failed");

    rc = av_hwdevice_ctx_create(&hw_device_ctx_, AV_HWDEVICE_TYPE_CUDA, nullptr, nullptr, 0);
    if (rc < 0) throw std::runtime_error("av_hwdevice_ctx_create CUDA failed: " + av_error(rc));
    hw_frames_ctx_ = av_hwframe_ctx_alloc(hw_device_ctx_);
    if (!hw_frames_ctx_) throw std::runtime_error("av_hwframe_ctx_alloc CUDA failed");
    AVHWFramesContext *frames_ctx = reinterpret_cast<AVHWFramesContext *>(hw_frames_ctx_->data);
    frames_ctx->format = AV_PIX_FMT_CUDA;
    frames_ctx->sw_format = AV_PIX_FMT_NV12;
    frames_ctx->width = width;
    frames_ctx->height = height;
    frames_ctx->initial_pool_size = std::max(4, pool_size);
    rc = av_hwframe_ctx_init(hw_frames_ctx_);
    if (rc < 0) throw std::runtime_error("av_hwframe_ctx_init CUDA failed: " + av_error(rc));

    AVRational fps = av_d2q(job.fps > 0 ? job.fps : 25.0, 100000);
    codec_->codec_id = codec->id;
    codec_->codec_type = AVMEDIA_TYPE_VIDEO;
    codec_->width = width;
    codec_->height = height;
    codec_->pix_fmt = find_pixel_format(codec, AV_PIX_FMT_CUDA);
    if (codec_->pix_fmt != AV_PIX_FMT_CUDA) throw std::runtime_error("h264_nvenc does not expose AV_PIX_FMT_CUDA");
    codec_->hw_frames_ctx = av_buffer_ref(hw_frames_ctx_);
    if (!codec_->hw_frames_ctx) throw std::runtime_error("av_buffer_ref hw_frames_ctx failed");
    codec_->time_base = av_inv_q(fps);
    codec_->framerate = fps;
    codec_->gop_size = 60;
    codec_->max_b_frames = 0;
    codec_->bit_rate = 12000000;
    if (format_->oformat->flags & AVFMT_GLOBALHEADER) codec_->flags |= AV_CODEC_FLAG_GLOBAL_HEADER;
    av_opt_set(codec_->priv_data, "preset", "p4", 0);
    av_opt_set(codec_->priv_data, "tune", "hq", 0);
    rc = avcodec_open2(codec_, codec, nullptr);
    if (rc < 0) throw std::runtime_error("avcodec_open2 h264_nvenc CUDA failed: " + av_error(rc));
    rc = avcodec_parameters_from_context(stream_->codecpar, codec_);
    if (rc < 0) throw std::runtime_error("avcodec_parameters_from_context CUDA failed: " + av_error(rc));
    stream_->time_base = codec_->time_base;
    if (!(format_->oformat->flags & AVFMT_NOFILE)) {
      rc = avio_open(&format_->pb, path_.c_str(), AVIO_FLAG_WRITE);
      if (rc < 0) throw std::runtime_error("avio_open CUDA failed: " + av_error(rc));
    }
    AVDictionary *mux_opts = nullptr;
    av_dict_set(&mux_opts, "movflags", "+faststart", 0);
    rc = avformat_write_header(format_, &mux_opts);
    av_dict_free(&mux_opts);
    if (rc < 0) throw std::runtime_error("avformat_write_header CUDA failed: " + av_error(rc));
    packet_ = av_packet_alloc();
    if (!packet_) throw std::runtime_error("encoder packet allocation failed");
  }

  ~LibavCudaNvencEncoder() {
    av_packet_free(&packet_);
    avcodec_free_context(&codec_);
    av_buffer_unref(&hw_frames_ctx_);
    av_buffer_unref(&hw_device_ctx_);
    if (format_) {
      if (!(format_->oformat->flags & AVFMT_NOFILE) && format_->pb) avio_closep(&format_->pb);
      avformat_free_context(format_);
    }
  }

  AVFrame *allocate_frame() {
    AVFrame *frame = av_frame_alloc();
    if (!frame) throw std::runtime_error("CUDA encoder frame allocation failed");
    frame->format = AV_PIX_FMT_CUDA;
    frame->width = codec_->width;
    frame->height = codec_->height;
    int rc = av_hwframe_get_buffer(hw_frames_ctx_, frame, 0);
    if (rc < 0) {
      av_frame_free(&frame);
      throw std::runtime_error("av_hwframe_get_buffer CUDA failed: " + av_error(rc));
    }
    return frame;
  }

  void write_hw_batch(const std::vector<AVFrame *> &frames, int frame_count) {
    for (int i = 0; i < frame_count; ++i) {
      AVFrame *frame = frames[static_cast<size_t>(i)];
      frame->pts = pts_++;
      encode(frame);
    }
  }

  void finish() {
    encode(nullptr);
    int rc = av_write_trailer(format_);
    if (rc < 0) throw std::runtime_error("av_write_trailer CUDA failed: " + av_error(rc));
    if (!(format_->oformat->flags & AVFMT_NOFILE) && format_->pb) avio_closep(&format_->pb);
  }

 private:
  void encode(AVFrame *frame) {
    int rc = avcodec_send_frame(codec_, frame);
    if (rc < 0) throw std::runtime_error("avcodec_send_frame CUDA failed: " + av_error(rc));
    while (true) {
      rc = avcodec_receive_packet(codec_, packet_);
      if (rc == AVERROR(EAGAIN) || rc == AVERROR_EOF) break;
      if (rc < 0) throw std::runtime_error("avcodec_receive_packet CUDA failed: " + av_error(rc));
      av_packet_rescale_ts(packet_, codec_->time_base, stream_->time_base);
      packet_->stream_index = stream_->index;
      rc = av_interleaved_write_frame(format_, packet_);
      av_packet_unref(packet_);
      if (rc < 0) throw std::runtime_error("av_interleaved_write_frame CUDA failed: " + av_error(rc));
    }
  }

  std::string path_;
  AVFormatContext *format_ = nullptr;
  AVCodecContext *codec_ = nullptr;
  AVStream *stream_ = nullptr;
  AVBufferRef *hw_device_ctx_ = nullptr;
  AVBufferRef *hw_frames_ctx_ = nullptr;
  AVPacket *packet_ = nullptr;
  int64_t pts_ = 0;
};

template <typename T>
class BlockingQueue {
 public:
  explicit BlockingQueue(size_t capacity) : capacity_(std::max<size_t>(1, capacity)) {}

  bool push(T item) {
    std::unique_lock<std::mutex> lock(mutex_);
    not_full_.wait(lock, [&] { return closed_ || items_.size() < capacity_; });
    if (closed_) return false;
    items_.push_back(item);
    not_empty_.notify_one();
    return true;
  }

  bool pop(T &item) {
    std::unique_lock<std::mutex> lock(mutex_);
    not_empty_.wait(lock, [&] { return closed_ || !items_.empty(); });
    if (items_.empty()) return false;
    item = items_.front();
    items_.pop_front();
    not_full_.notify_one();
    return true;
  }

  void close() {
    {
      std::lock_guard<std::mutex> lock(mutex_);
      closed_ = true;
    }
    not_empty_.notify_all();
    not_full_.notify_all();
  }

  size_t size() const {
    std::lock_guard<std::mutex> lock(mutex_);
    return items_.size();
  }

 private:
  size_t capacity_;
  mutable std::mutex mutex_;
  std::condition_variable not_empty_;
  std::condition_variable not_full_;
  std::deque<T> items_;
  bool closed_ = false;
};

struct DecodedBatch {
  std::vector<AVFrame *> frames;
  int frame_count = 0;
};

struct OutputBatch {
  uint8_t *data = nullptr;
  std::vector<AVFrame *> hw_frames;
  int frame_count = 0;
};

static double fps_from(int frames, long long microseconds) {
  return frames / std::max(0.001, microseconds / 1000000.0);
}

int main(int argc, char **argv) {
  try {
    if (argc < 2) fail("usage: archive-video-worker.exe job.json");
    Job job = parse_job(argv[1]);
    if (job.input_width % 2 != 0 || job.input_height % 2 != 0) throw std::runtime_error("input dimensions must be even");
    int out_h = std::max(2, (job.output_height / 2) * 2);
    int out_w = std::max(2, static_cast<int>(std::round(job.input_width * (double)out_h / job.input_height / 2.0) * 2));
    size_t y_pitch_samples = static_cast<size_t>(job.input_width);
    size_t uv_pitch_samples = static_cast<size_t>(job.input_width / 2);
    size_t y_frame_samples = y_pitch_samples * job.input_height;
    size_t uv_frame_samples = uv_pitch_samples * job.input_height;
    size_t y_batch_bytes = y_frame_samples * job.batch_size * sizeof(uint16_t);
    size_t uv_batch_bytes = uv_frame_samples * job.batch_size * sizeof(uint16_t);
    size_t out_frame_bytes = static_cast<size_t>(out_w) * out_h * 3 / 2;
    size_t out_batch_bytes = out_frame_bytes * job.batch_size;

    Lut lut = read_lut(job.lut_path);
    float *d_lut = nullptr;
    uint16_t *d_y = nullptr;
    uint16_t *d_u = nullptr;
    uint16_t *d_v = nullptr;
    uint8_t *d_out = nullptr;
    cudaStream_t stream = nullptr;
    cudaStreamCreate(&stream);
    cudaMalloc(&d_lut, lut.values.size() * sizeof(float));
    cudaMemcpyAsync(d_lut, lut.values.data(), lut.values.size() * sizeof(float), cudaMemcpyHostToDevice, stream);
    cudaMalloc(&d_y, y_batch_bytes);
    cudaMalloc(&d_u, uv_batch_bytes);
    cudaMalloc(&d_v, uv_batch_bytes);
    cudaMalloc(&d_out, out_batch_bytes);

    const size_t pipeline_depth = static_cast<size_t>(std::max(1, std::min(4, job.pipeline_depth)));
    const int encoder_pool_frames =
        job.encoder_pool_frames > 0
            ? job.encoder_pool_frames
            : std::max(4, static_cast<int>(pipeline_depth * static_cast<size_t>(job.batch_size) + 2));
    bool zero_copy = false;
    bool download = true;
    std::string zero_copy_fallback_reason;
    std::unique_ptr<LibavCudaNvencEncoder> cuda_encoder;
    std::unique_ptr<LibavNvencEncoder> host_encoder;
    if (job.zero_copy) {
      try {
        cuda_encoder = std::make_unique<LibavCudaNvencEncoder>(job, out_w, out_h, encoder_pool_frames);
        zero_copy = true;
        download = false;
      } catch (const std::exception &exc) {
        zero_copy_fallback_reason = exc.what();
        cuda_encoder.reset();
        host_encoder = std::make_unique<LibavNvencEncoder>(job, out_w, out_h);
      }
    } else {
      zero_copy_fallback_reason = "disabled_by_default_pinned_pipeline_is_faster_on_current_benchmark";
      host_encoder = std::make_unique<LibavNvencEncoder>(job, out_w, out_h);
    }

    std::vector<std::unique_ptr<DecodedBatch>> decoded_storage;
    std::vector<std::unique_ptr<OutputBatch>> output_storage;
    decoded_storage.reserve(pipeline_depth);
      output_storage.reserve(pipeline_depth);
    BlockingQueue<DecodedBatch *> free_decoded(pipeline_depth);
    BlockingQueue<DecodedBatch *> decoded_queue(pipeline_depth);
    BlockingQueue<OutputBatch *> free_output(pipeline_depth);
    BlockingQueue<OutputBatch *> output_queue(pipeline_depth);

    for (size_t i = 0; i < pipeline_depth; ++i) {
      auto batch = std::make_unique<DecodedBatch>();
      batch->frames.resize(static_cast<size_t>(job.batch_size), nullptr);
      for (AVFrame *&frame : batch->frames) {
        frame = av_frame_alloc();
        if (!frame) throw std::runtime_error("frame pool allocation failed");
      }
      free_decoded.push(batch.get());
      decoded_storage.push_back(std::move(batch));

      auto output = std::make_unique<OutputBatch>();
      if (zero_copy) {
        output->hw_frames.reserve(static_cast<size_t>(job.batch_size));
        for (int frame_index = 0; frame_index < job.batch_size; ++frame_index) {
          output->hw_frames.push_back(cuda_encoder->allocate_frame());
        }
      } else {
        cudaMallocHost(&output->data, out_batch_bytes);
        if (!output->data) throw std::runtime_error("output pinned buffer allocation failed");
      }
      free_output.push(output.get());
      output_storage.push_back(std::move(output));
    }

    std::cout << "{\"event\":\"start\",\"profile\":\"native_cuda_worker\",\"output_width\":" << out_w
              << ",\"output_height\":" << out_h << ",\"batch_size\":" << job.batch_size
              << ",\"output_pix_fmt\":\"nv12\",\"output_bit_depth\":8,\"output_chroma\":\"4:2:0\""
              << ",\"plane_pack\":false,\"upload_mode\":\"cudaMemcpy2DAsync_planes\""
              << ",\"encode\":\"" << (zero_copy ? "libavcodec_nvenc_cuda_surface" : "libavcodec_nvenc") << "\""
              << ",\"buffer_pool\":true,\"pipeline\":\"p1a_decode_cuda_encode_threads\""
              << ",\"pipeline_depth\":" << pipeline_depth
              << ",\"encoder_pool_frames\":" << encoder_pool_frames
              << ",\"zero_copy\":" << (zero_copy ? "true" : "false")
              << ",\"download\":" << (download ? "true" : "false")
              << ",\"zero_copy_fallback_reason\":\"" << (zero_copy ? "" : json_escape_text(zero_copy_fallback_reason)) << "\"}" << std::endl;

    auto started = std::chrono::steady_clock::now();
    std::atomic<int> decoded_frames{0};
    std::atomic<int> cuda_frames{0};
    std::atomic<int> encoded_frames{0};
    std::atomic<long long> decode_us{0};
    std::atomic<long long> cuda_us{0};
    std::atomic<long long> encode_us{0};
    std::atomic<bool> done{false};
    std::mutex error_mutex;
    std::exception_ptr first_error = nullptr;

    auto close_all = [&]() {
      free_decoded.close();
      decoded_queue.close();
      free_output.close();
      output_queue.close();
    };
    auto record_error = [&](std::exception_ptr error) {
      {
        std::lock_guard<std::mutex> lock(error_mutex);
        if (!first_error) first_error = error;
      }
      close_all();
    };

    std::thread decode_thread([&]() {
      try {
        LibavDecoder decoder(job);
        while (true) {
          DecodedBatch *batch = nullptr;
          if (!free_decoded.pop(batch)) break;
          auto decode_start = std::chrono::steady_clock::now();
          int count = 0;
          for (; count < job.batch_size; ++count) {
            if (!decoder.read_frame_into(batch->frames[static_cast<size_t>(count)])) break;
          }
          auto elapsed = std::chrono::duration_cast<std::chrono::microseconds>(
              std::chrono::steady_clock::now() - decode_start).count();
          decode_us.fetch_add(elapsed);
          batch->frame_count = count;
          if (count == 0) {
            free_decoded.push(batch);
            decoded_queue.close();
            break;
          }
          decoded_frames.fetch_add(count);
          if (!decoded_queue.push(batch)) break;
        }
        decoded_queue.close();
      } catch (...) {
        record_error(std::current_exception());
      }
    });

    std::thread cuda_thread([&]() {
      try {
        DecodedBatch *decoded = nullptr;
        while (decoded_queue.pop(decoded)) {
          OutputBatch *output = nullptr;
          if (!free_output.pop(output)) break;
          size_t frames_in_batch = static_cast<size_t>(decoded->frame_count);
          size_t actual_out = out_frame_bytes * frames_in_batch;
          auto cuda_start = std::chrono::steady_clock::now();
          for (size_t f = 0; f < frames_in_batch; ++f) {
            AVFrame *frame = decoded->frames[f];
            cudaMemcpy2DAsync(
                d_y + f * y_frame_samples,
                y_pitch_samples * sizeof(uint16_t),
                frame->data[0],
                frame->linesize[0],
                static_cast<size_t>(job.input_width) * sizeof(uint16_t),
                static_cast<size_t>(job.input_height),
                cudaMemcpyHostToDevice,
                stream);
            cudaMemcpy2DAsync(
                d_u + f * uv_frame_samples,
                uv_pitch_samples * sizeof(uint16_t),
                frame->data[1],
                frame->linesize[1],
                static_cast<size_t>(job.input_width / 2) * sizeof(uint16_t),
                static_cast<size_t>(job.input_height),
                cudaMemcpyHostToDevice,
                stream);
            cudaMemcpy2DAsync(
                d_v + f * uv_frame_samples,
                uv_pitch_samples * sizeof(uint16_t),
                frame->data[2],
                frame->linesize[2],
                static_cast<size_t>(job.input_width / 2) * sizeof(uint16_t),
                static_cast<size_t>(job.input_height),
                cudaMemcpyHostToDevice,
                stream);
          }
          dim3 block(16, 16);
          dim3 grid((out_w + 15) / 16, (out_h + 15) / 16, static_cast<unsigned int>(frames_in_batch));
          convert_kernel_planes<<<grid, block, 0, stream>>>(
              d_y, d_u, d_v, d_out, d_lut, lut.size, job.input_width, job.input_height, out_w, out_h,
              static_cast<int>(frames_in_batch), y_frame_samples, uv_frame_samples, y_pitch_samples, uv_pitch_samples);
          if (zero_copy) {
            for (size_t f = 0; f < frames_in_batch; ++f) {
              AVFrame *hw_frame = output->hw_frames[f];
              uint8_t *src = d_out + f * out_frame_bytes;
              uint8_t *dst_y = hw_frame->data[0];
              uint8_t *dst_uv = hw_frame->data[1] ? hw_frame->data[1] : hw_frame->data[0] + static_cast<size_t>(hw_frame->linesize[0]) * out_h;
              int y_linesize = hw_frame->linesize[0];
              int uv_linesize = hw_frame->linesize[1] > 0 ? hw_frame->linesize[1] : hw_frame->linesize[0];
              cudaMemcpy2DAsync(dst_y, y_linesize, src, out_w, out_w, out_h, cudaMemcpyDeviceToDevice, stream);
              cudaMemcpy2DAsync(dst_uv, uv_linesize, src + static_cast<size_t>(out_w) * out_h, out_w, out_w, out_h / 2, cudaMemcpyDeviceToDevice, stream);
            }
          } else {
            cudaMemcpyAsync(output->data, d_out, actual_out, cudaMemcpyDeviceToHost, stream);
          }
          cudaStreamSynchronize(stream);
          auto elapsed = std::chrono::duration_cast<std::chrono::microseconds>(
              std::chrono::steady_clock::now() - cuda_start).count();
          cuda_us.fetch_add(elapsed);
          output->frame_count = decoded->frame_count;
          cuda_frames.fetch_add(decoded->frame_count);
          for (int f = 0; f < decoded->frame_count; ++f) av_frame_unref(decoded->frames[static_cast<size_t>(f)]);
          decoded->frame_count = 0;
          free_decoded.push(decoded);
          if (!output_queue.push(output)) break;
        }
        output_queue.close();
      } catch (...) {
        record_error(std::current_exception());
      }
    });

    std::thread encode_thread([&]() {
      try {
        OutputBatch *output = nullptr;
        while (output_queue.pop(output)) {
          auto encode_start = std::chrono::steady_clock::now();
          if (zero_copy) {
            cuda_encoder->write_hw_batch(output->hw_frames, output->frame_count);
          } else {
            host_encoder->write_nv12_batch(output->data, output->frame_count);
          }
          auto elapsed = std::chrono::duration_cast<std::chrono::microseconds>(
              std::chrono::steady_clock::now() - encode_start).count();
          encode_us.fetch_add(elapsed);
          encoded_frames.fetch_add(output->frame_count);
          output->frame_count = 0;
          free_output.push(output);
        }
        if (zero_copy) {
          cuda_encoder->finish();
        } else {
          host_encoder->finish();
        }
      } catch (...) {
        record_error(std::current_exception());
      }
    });

    std::thread progress_thread([&]() {
      auto last = started;
      while (!done.load()) {
        std::this_thread::sleep_for(std::chrono::milliseconds(250));
        auto now = std::chrono::steady_clock::now();
        double since_last = std::chrono::duration<double>(now - last).count();
        if (since_last < 0.5 && !done.load()) continue;
        int frames = encoded_frames.load();
        double elapsed = std::chrono::duration<double>(now - started).count();
        double decode_fps = fps_from(decoded_frames.load(), decode_us.load());
        double cuda_fps = fps_from(cuda_frames.load(), cuda_us.load());
        double encode_fps = fps_from(encoded_frames.load(), encode_us.load());
        std::cout << "{\"event\":\"progress\",\"frames_done\":" << frames << ",\"fps_average\":" << (frames / elapsed)
                  << ",\"decode_fps\":" << decode_fps << ",\"cuda_fps\":" << cuda_fps << ",\"encode_fps\":" << encode_fps
                  << ",\"queue_depth_decode\":" << decoded_queue.size() << ",\"queue_depth_encode\":" << output_queue.size()
                  << ",\"stage_wait_ms\":0"
                  << ",\"elapsed_ms\":" << static_cast<long long>(elapsed * 1000) << "}" << std::endl;
        last = now;
      }
    });

    decode_thread.join();
    cuda_thread.join();
    encode_thread.join();
    done.store(true);
    progress_thread.join();

    std::exception_ptr captured_error = nullptr;
    {
      std::lock_guard<std::mutex> lock(error_mutex);
      captured_error = first_error;
    }
    for (auto &batch : decoded_storage) {
      for (AVFrame *&frame : batch->frames) {
        if (frame) {
          av_frame_unref(frame);
          av_frame_free(&frame);
        }
      }
    }
    for (auto &output : output_storage) {
      if (output->data) {
        cudaFreeHost(output->data);
        output->data = nullptr;
      }
      for (AVFrame *&frame : output->hw_frames) {
        if (frame) {
          av_frame_unref(frame);
          av_frame_free(&frame);
        }
      }
    }
    cudaFree(d_lut);
    cudaFree(d_y);
    cudaFree(d_u);
    cudaFree(d_v);
    cudaFree(d_out);
    cudaStreamDestroy(stream);
    if (captured_error) std::rethrow_exception(captured_error);

    std::string tmp = job.target_path + ".tmp.mp4";
    MoveFileExW(widen(tmp).c_str(), widen(job.target_path).c_str(), MOVEFILE_REPLACE_EXISTING);
    double elapsed = std::chrono::duration<double>(std::chrono::steady_clock::now() - started).count();
    int frames = encoded_frames.load();
    double decode_fps = fps_from(decoded_frames.load(), decode_us.load());
    double cuda_fps = fps_from(cuda_frames.load(), cuda_us.load());
    double encode_fps = fps_from(encoded_frames.load(), encode_us.load());
    std::cout << "{\"event\":\"completed\",\"profile\":\"native_cuda_worker\",\"frames_done\":" << frames
              << ",\"fps_average\":" << (frames / std::max(0.001, elapsed)) << ",\"elapsed_ms\":"
              << static_cast<long long>(elapsed * 1000) << ",\"output_width\":" << out_w
              << ",\"output_height\":" << out_h
              << ",\"decode_fps\":" << decode_fps << ",\"cuda_fps\":" << cuda_fps << ",\"encode_fps\":" << encode_fps
              << ",\"output_pix_fmt\":\"nv12\",\"output_bit_depth\":8,\"output_chroma\":\"4:2:0\""
              << ",\"plane_pack\":false,\"upload_mode\":\"cudaMemcpy2DAsync_planes\""
              << ",\"encode\":\"" << (zero_copy ? "libavcodec_nvenc_cuda_surface" : "libavcodec_nvenc") << "\""
              << ",\"buffer_pool\":true,\"pipeline\":\"p1a_decode_cuda_encode_threads\""
              << ",\"pipeline_depth\":" << pipeline_depth
              << ",\"encoder_pool_frames\":" << encoder_pool_frames
              << ",\"zero_copy\":" << (zero_copy ? "true" : "false")
              << ",\"download\":" << (download ? "true" : "false")
              << ",\"zero_copy_fallback_reason\":\"" << (zero_copy ? "" : json_escape_text(zero_copy_fallback_reason)) << "\"}" << std::endl;
    return 0;
  } catch (const std::exception &exc) {
    fail(exc.what());
  }
}
