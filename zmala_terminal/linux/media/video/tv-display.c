/* One EGL surface per isolated TV playback process. */
#include <EGL/egl.h>
#include <GLES3/gl3.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

static EGLDisplay display;
static EGLSurface surface;
static EGLContext context;
static EGLint output_height, output_width;
struct panel {
    GLuint fbo, texture;
    int width, height;
};
static struct panel volume, progress;
static int volume_paused;
static GLuint program, textures[3];
static int widths[3], heights[3];

static const char vertex[] =
    "#version 300 es\n"
    "out vec2 uv;"
    "void main(){"
    "vec2 p=vec2(float((gl_VertexID<<1)&2),float(gl_VertexID&2));"
    "gl_Position=vec4(p*2.0-1.0,0.,1.);uv=vec2(p.x,1.-p.y);}";
static const char fragment[] =
    "#version 300 es\n"
    "precision highp float;"
    "in vec2 uv; out vec4 color;"
    "uniform sampler2D Y,U,V; uniform bool hd, sharpen;"
    "void main(){"
    /* Sharpen upscaled luminance only. Gate low contrast noise and limit halos. */
    "float l=texture(Y,uv).r;"
    "vec2 size=vec2(textureSize(Y,0));"
    "if (sharpen) {"
    "vec2 stepSize=1./size;"
    "float a=texture(Y,uv+vec2(stepSize.x,0.)).r;"
    "float b=texture(Y,uv-vec2(stepSize.x,0.)).r;"
    "float c=texture(Y,uv+vec2(0.,stepSize.y)).r;"
    "float d=texture(Y,uv-vec2(0.,stepSize.y)).r;"
    "float lo=min(min(a,b),min(c,d));"
    "float hi=max(max(a,b),max(c,d));"
    "float amount=.5*smoothstep(.03,.12,hi-lo);"
    "float detail=clamp(l-(a+b+c+d)*.25,-.08,.08);"
    "l=clamp(l+detail*amount,min(l,lo),max(l,hi));"
    "}"
    "float y=1.164384*(l-16./255.);"
    "float u=texture(U,uv).r-128./255.;"
    "float v=texture(V,uv).r-128./255.;"
    "vec3 chroma=hd?vec3(1.793*v,-.213*u-.533*v,2.112*u)"
    ":vec3(1.596*v,-.392*u-.813*v,2.017*u);"
    "color=vec4(y+chroma,1.);}";

static int attach(GLenum type, const char *source) {
    GLuint shader = glCreateShader(type);
    glShaderSource(shader, 1, &source, NULL);
    glCompileShader(shader);
    GLint ok = 0;
    glGetShaderiv(shader, GL_COMPILE_STATUS, &ok);
    if (ok) glAttachShader(program, shader);
    glDeleteShader(shader);
    return ok;
}

void tv_close(void) {
    if (display == EGL_NO_DISPLAY) return;
    eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
    if (surface) eglDestroySurface(display, surface);
    if (context) eglDestroyContext(display, context);
    eglTerminate(display);
    display = EGL_NO_DISPLAY;
    context = EGL_NO_CONTEXT;
    surface = EGL_NO_SURFACE;
}

// @llr LLR-TERM-CONFIG-019
int tv_open(uintptr_t window) {
    EGLConfig config;
    EGLint count;
    const EGLint options[] = { EGL_SURFACE_TYPE, EGL_WINDOW_BIT,
        EGL_RENDERABLE_TYPE, EGL_OPENGL_ES3_BIT, EGL_RED_SIZE, 8,
        EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 0, EGL_NONE };
    const EGLint version[] = { EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE };
    display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    if (!display || !eglInitialize(display, NULL, NULL) ||
        !eglChooseConfig(display, options, &config, 1, &count) || count != 1) return 0;
    context = eglCreateContext(display, config, EGL_NO_CONTEXT, version);
    if (!context) return 0;
    surface = eglCreateWindowSurface(display, config, (EGLNativeWindowType)window, NULL);
    if (!surface || !eglMakeCurrent(display, surface, surface, context)) return 0;
    if (!eglQuerySurface(display, surface, EGL_HEIGHT, &output_height)) return 0;
    const char *renderer = (const char *)glGetString(GL_RENDERER);
    if (!renderer || strstr(renderer,"llvmpipe") || strstr(renderer,"softpipe")) return 0;
    if (!eglQuerySurface(display, surface, EGL_WIDTH, &output_width)) return 0;
    program = glCreateProgram();
    if (!attach(GL_VERTEX_SHADER, vertex) || !attach(GL_FRAGMENT_SHADER, fragment)) return 0;
    glLinkProgram(program);
    GLint ok = 0;
    glGetProgramiv(program, GL_LINK_STATUS, &ok);
    if (!ok) return 0;
    glUseProgram(program);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    glGenTextures(3, textures);
    for (int i = 0; i < 3; i++) {
        widths[i] = heights[i] = 0;
        char name[] = {"YUV"[i], 0};
        glUniform1i(glGetUniformLocation(program, name), i);
        glActiveTexture(GL_TEXTURE0+i);
        glBindTexture(GL_TEXTURE_2D, textures[i]);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    }
    fprintf(stderr,"TV renderer: %s\n",renderer);
    return glGetError() == GL_NO_ERROR;
}

static void upload_panel(struct panel *panel, int width, int height, const uint8_t *rgba) {
    panel->width = width;
    panel->height = height;
    if (!width) return;
    if (!panel->texture) {
        glGenTextures(1, &panel->texture);
        glGenFramebuffers(1, &panel->fbo);
    }
    glActiveTexture(GL_TEXTURE3);
    glBindTexture(GL_TEXTURE_2D, panel->texture);
    glPixelStorei(GL_UNPACK_ROW_LENGTH, 0);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, width, height, 0, GL_RGBA, GL_UNSIGNED_BYTE, rgba);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, panel->fbo);
    glFramebufferTexture2D(GL_READ_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, panel->texture, 0);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, 0);
}

void tv_volume(int width, int height, const uint8_t *rgba, int paused) {
    volume_paused = paused;
    upload_panel(&volume, width, height, rgba);
}

void tv_progress(int width, int height, const uint8_t *rgba) {
    upload_panel(&progress, width, height, rgba);
}

static void draw_panel(const struct panel *panel, int width, int bottom, int centered) {
    if (!panel->width) return;
    int height = width * panel->height / panel->width;
    int left = (output_width - width) / 2;
    if (centered) bottom -= height / 2;
    glBindFramebuffer(GL_READ_FRAMEBUFFER, panel->fbo);
    glBlitFramebuffer(0, panel->height, panel->width, 0, left, bottom, left+width, bottom+height,
                      GL_COLOR_BUFFER_BIT, GL_LINEAR);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, 0);
}

int tv_present(void) {
    glDrawArrays(GL_TRIANGLES, 0, 3);
    draw_panel(&progress, output_width * 76 / 100, output_height * 6 / 100, 0);
    draw_panel(&volume, output_width / 2, output_height * (volume_paused ? 47 : 32) / 100, 1);
    return glGetError() == GL_NO_ERROR && eglSwapBuffers(display, surface);
}

int tv_frame(int width, int height, int hd, const uint8_t *y, int ys,
             const uint8_t *u, int us, const uint8_t *v, int vs) {
    const uint8_t *planes[] = {y,u,v};
    int strides[] = {ys,us,vs};
    glUniform1i(glGetUniformLocation(program, "hd"), hd);
    glUniform1i(glGetUniformLocation(program, "sharpen"), height < output_height);
    for (int i = 0; i < 3; i++) {
        int w = i ? (width+1)/2 : width, h = i ? (height+1)/2 : height;
        if (w <= 0 || h <= 0 || strides[i] < w) return 0;
        glActiveTexture(GL_TEXTURE0+i);
        glPixelStorei(GL_UNPACK_ROW_LENGTH, strides[i]);
        if (widths[i] != w || heights[i] != h) {
            glTexImage2D(GL_TEXTURE_2D,0,GL_R8,w,h,0,GL_RED,GL_UNSIGNED_BYTE,planes[i]);
            widths[i] = w;
            heights[i] = h;
        } else {
            glTexSubImage2D(GL_TEXTURE_2D,0,0,0,w,h,GL_RED,GL_UNSIGNED_BYTE,planes[i]);
        }
    }
    return tv_present();
}
