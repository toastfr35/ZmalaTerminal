/* GLES child surface for the moving family cards. One thread owns EGL at a time. */
#include <X11/Xlib.h>
#include <EGL/egl.h>
#include <GLES3/gl3.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

static Display *x11;
static Window window;
static EGLDisplay display;
static EGLSurface surface;
static EGLContext context;
static GLuint program;
static GLint rect, viewport;
static int visible;

static int shader(GLenum type, const char *src) {
    GLuint id = glCreateShader(type);
    glShaderSource(id, 1, &src, NULL);
    glCompileShader(id);
    GLint ok = 0;
    glGetShaderiv(id, GL_COMPILE_STATUS, &ok);
    if (ok) glAttachShader(program, id);
    glDeleteShader(id);
    return ok;
}

void cards_hide(void) {
    if (visible) {
        XUnmapWindow(x11, window);
        XFlush(x11);
        visible = 0;
    }
}

void cards_close(void) {
    cards_hide();
    if (display) {
        if (eglGetCurrentContext() == context)
            eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
        if (surface) eglDestroySurface(display, surface);
        if (context) eglDestroyContext(display, context);
        eglTerminate(display);
    }
    if (window) XDestroyWindow(x11, window);
    if (x11) XCloseDisplay(x11);
    display = EGL_NO_DISPLAY;
    context = EGL_NO_CONTEXT;
    surface = EGL_NO_SURFACE;
    window = 0;
    x11 = NULL;
}

// @llr LLR-TERM-UI-019
int cards_open(uintptr_t parent, int width, int height) {
    if (x11 || !parent || width <= 0 || height <= 0) return 0;
    x11 = XOpenDisplay(NULL);
    if (!x11) return 0;
    window = XCreateSimpleWindow(x11, parent, 0, 0, width, height, 0, 0, 0);
    // Preserve the final frame during X11 exposure until Tk repaints the canvas.
    XSetWindowBackgroundPixmap(x11, parent, None);
    XSetWindowBackgroundPixmap(x11, window, None);
    XSync(x11, False);
    display = eglGetDisplay((EGLNativeDisplayType)x11);
    EGLConfig config;
    EGLint count;
    const EGLint attrs[] = {EGL_SURFACE_TYPE, EGL_WINDOW_BIT, EGL_RENDERABLE_TYPE,
        EGL_OPENGL_ES3_BIT, EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_NONE};
    const EGLint ver[] = {EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE};
    if (!display || !eglInitialize(display, NULL, NULL) ||
        !eglChooseConfig(display, attrs, &config, 1, &count) || !count) return 0;
    context = eglCreateContext(display, config, EGL_NO_CONTEXT, ver);
    surface = eglCreateWindowSurface(display, config, window, NULL);
    if (!context || !surface || !eglMakeCurrent(display, surface, surface, context)) return 0;
    const char *driver = (const char *)glGetString(GL_RENDERER);
    if (!driver || !strstr(driver, "V3D") || !eglSwapInterval(display, 1)) return 0;
    program = glCreateProgram();
    if (!shader(GL_VERTEX_SHADER,
        "#version 300 es\n"
        "out vec2 uv;uniform vec4 rect;uniform vec2 viewport;"
        "void main(){uv=vec2(gl_VertexID&1,gl_VertexID>>1);"
        "vec2 p=(rect.xy+uv*rect.zw)/viewport;"
        "gl_Position=vec4(p.x*2.-1.,1.-p.y*2.,0.,1.);}") ||
        !shader(GL_FRAGMENT_SHADER,
        "#version 300 es\n"
        "precision highp float;in vec2 uv;uniform sampler2D tex;out vec4 color;"
        "void main(){color=texture(tex,uv);}")) return 0;
    glLinkProgram(program);
    GLint linked = 0;
    glGetProgramiv(program, GL_LINK_STATUS, &linked);
    if (!linked) return 0;
    glUseProgram(program);
    viewport = glGetUniformLocation(program, "viewport");
    rect = glGetUniformLocation(program, "rect");
    glUniform2f(viewport, width, height);
    glViewport(0, 0, width, height);
    glEnable(GL_BLEND);
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
    fprintf(stderr, "Carousel GLES: %s, %dx%d\n", driver, width, height);
    return glGetError() == GL_NO_ERROR;
}

int cards_release(void) {
    return eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
}

int cards_begin(void) {
    return context && (eglGetCurrentContext() == context ||
                       eglMakeCurrent(display, surface, surface, context));
}

GLuint cards_upload(int width, int height, const void *data) {
    GLuint id = 0;
    glGenTextures(1, &id);
    glBindTexture(GL_TEXTURE_2D, id);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, width, height, 0, GL_RGBA, GL_UNSIGNED_BYTE, data);
    if (glGetError() == GL_NO_ERROR) return id;
    glDeleteTextures(1, &id);
    return 0;
}

void cards_delete(GLuint id) {
    glDeleteTextures(1, &id);
}

void cards_draw(GLuint id, float x, float y, float w, float h) {
    glBindTexture(GL_TEXTURE_2D, id);
    glUniform4f(rect, x, y, w, h);
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
}

int cards_present(void) {
    if (!visible) {
        XMapRaised(x11, window);
        XFlush(x11);
        visible = 1;
    }
    return glGetError() == GL_NO_ERROR && eglSwapBuffers(display, surface);
}
