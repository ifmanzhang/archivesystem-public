export type GLResourceState = {
  gl: WebGLRenderingContext | WebGL2RenderingContext;
  program: WebGLProgram;
  positionBuffer: WebGLBuffer;
  texcoordBuffer: WebGLBuffer;
  texture: WebGLTexture | null;
  positionLocation: number;
  texcoordLocation: number;
  scaleLocation: WebGLUniformLocation | null;
  offsetLocation: WebGLUniformLocation | null;
  samplerLocation: WebGLUniformLocation | null;
};

export type LoadedImageSource = HTMLImageElement | ImageBitmap;

export type TransformState = {
  zoom: number;
  offsetX: number;
  offsetY: number;
};

export const WEBGL_IMAGE_TEXCOORDS = [0, 1, 1, 1, 0, 0, 0, 0, 1, 1, 1, 0] as const;
export const WEBGL_UNPACK_FLIP_Y = false;

const vertexShaderSource = `
attribute vec2 a_position;
attribute vec2 a_texcoord;
uniform vec2 u_scale;
uniform vec2 u_offset;
varying vec2 v_texcoord;

void main() {
  vec2 position = a_position * u_scale + u_offset;
  gl_Position = vec4(position, 0.0, 1.0);
  v_texcoord = a_texcoord;
}
`;

const fragmentShaderSource = `
precision highp float;
uniform sampler2D u_image;
varying vec2 v_texcoord;

void main() {
  gl_FragColor = texture2D(u_image, v_texcoord);
}
`;

export function createContext(canvas: HTMLCanvasElement) {
  return (
    canvas.getContext("webgl2", { alpha: false, antialias: false, preserveDrawingBuffer: false }) ||
    canvas.getContext("webgl", { alpha: false, antialias: false, preserveDrawingBuffer: false })
  );
}

export function createResources(gl: WebGLRenderingContext | WebGL2RenderingContext): GLResourceState | null {
  const vertexShader = compileShader(gl, gl.VERTEX_SHADER, vertexShaderSource);
  const fragmentShader = compileShader(gl, gl.FRAGMENT_SHADER, fragmentShaderSource);
  if (!vertexShader || !fragmentShader) return null;

  const program = gl.createProgram();
  if (!program) return null;
  gl.attachShader(program, vertexShader);
  gl.attachShader(program, fragmentShader);
  gl.linkProgram(program);
  gl.deleteShader(vertexShader);
  gl.deleteShader(fragmentShader);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    gl.deleteProgram(program);
    return null;
  }

  const positionBuffer = gl.createBuffer();
  const texcoordBuffer = gl.createBuffer();
  if (!positionBuffer || !texcoordBuffer) {
    gl.deleteProgram(program);
    return null;
  }

  gl.bindBuffer(gl.ARRAY_BUFFER, positionBuffer);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]), gl.STATIC_DRAW);
  gl.bindBuffer(gl.ARRAY_BUFFER, texcoordBuffer);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(WEBGL_IMAGE_TEXCOORDS), gl.STATIC_DRAW);

  return {
    gl,
    program,
    positionBuffer,
    texcoordBuffer,
    texture: null,
    positionLocation: gl.getAttribLocation(program, "a_position"),
    texcoordLocation: gl.getAttribLocation(program, "a_texcoord"),
    scaleLocation: gl.getUniformLocation(program, "u_scale"),
    offsetLocation: gl.getUniformLocation(program, "u_offset"),
    samplerLocation: gl.getUniformLocation(program, "u_image"),
  };
}

export async function loadImageSource(src: string): Promise<LoadedImageSource> {
  if (typeof window !== "undefined" && typeof window.createImageBitmap === "function" && typeof window.fetch === "function") {
    try {
      const response = await fetch(src, { cache: "no-store" });
      if (response.ok) {
        const blob = await response.blob();
        return await window.createImageBitmap(blob, { imageOrientation: "from-image" });
      }
    } catch {
      // Some WebViews cannot fetch app-local URLs; the normal image element fallback still works.
    }
  }
  return loadHtmlImage(src);
}

function loadHtmlImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.decoding = "async";
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error("image load failed"));
    image.src = src;
  });
}

export function imageSourceWidth(image: LoadedImageSource) {
  return image instanceof HTMLImageElement ? image.naturalWidth || image.width : image.width;
}

export function imageSourceHeight(image: LoadedImageSource) {
  return image instanceof HTMLImageElement ? image.naturalHeight || image.height : image.height;
}

export function disposeImageSource(image: LoadedImageSource | null) {
  if (image && "close" in image) image.close();
}

function compileShader(gl: WebGLRenderingContext | WebGL2RenderingContext, type: number, source: string) {
  const shader = gl.createShader(type);
  if (!shader) return null;
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    gl.deleteShader(shader);
    return null;
  }
  return shader;
}
