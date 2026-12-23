cmake_minimum_required(VERSION 3.24)

project(archive_video_worker LANGUAGES CXX CUDA)

add_executable(archive-video-worker archive_video_worker.cu)

target_compile_features(archive-video-worker PRIVATE cxx_std_17)
target_compile_definitions(archive-video-worker PRIVATE NOMINMAX)

set(ARCHIVE_FFMPEG_PREFIX "${CMAKE_CURRENT_SOURCE_DIR}/../../.downloads/ffmpeg_gyan/extract/ffmpeg-8.1.1-full_build-shared" CACHE PATH "FFmpeg development prefix")
target_include_directories(archive-video-worker PRIVATE "${ARCHIVE_FFMPEG_PREFIX}/include")
target_link_directories(archive-video-worker PRIVATE "${ARCHIVE_FFMPEG_PREFIX}/lib")
target_link_libraries(archive-video-worker PRIVATE avformat avcodec avutil swscale)

set_target_properties(
  archive-video-worker
  PROPERTIES
    CUDA_STANDARD 17
    CUDA_STANDARD_REQUIRED ON
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/build/Release"
)

if(MSVC)
  target_compile_options(archive-video-worker PRIVATE
    $<$<COMPILE_LANGUAGE:CXX>:/O2>
    $<$<COMPILE_LANGUAGE:CXX>:/EHsc>
    $<$<COMPILE_LANGUAGE:CUDA>:--use-local-env>
    $<$<COMPILE_LANGUAGE:CUDA>:--allow-unsupported-compiler>
    $<$<COMPILE_LANGUAGE:CUDA>:-Xcompiler=/O2>
    $<$<COMPILE_LANGUAGE:CUDA>:-Xcompiler=/EHsc>
  )
endif()
