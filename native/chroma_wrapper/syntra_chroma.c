/*
 * Syntra Studio — DLL no lugar da RzChromaSDK64.dll da Razer, colocada na pasta do jogo (método avançado, opcional).
 *
 * O jogo carrega esta DLL achando que é o Razer Chroma SDK. Cada efeito que ele cria (teclado, mouse, mousepad,
 * headset, keypad, Chroma Link) vira uma grade de cores numa memória compartilhada "Local\SyntraStudioChroma", que o
 * Syntra lê e mostra nos seus aparelhos. Nada é enviado para a Razer. Ideia do wrapper do projeto Aurora (MIT);
 * o código é próprio, escrito a partir dos tipos públicos do Razer Chroma SDK.
 *
 * SPDX-License-Identifier: GPL-2.0-or-later
 */
#include <windows.h>
#include <stdint.h>
#include <string.h>

typedef LONG RZRESULT;
typedef GUID RZEFFECTID;
typedef GUID RZDEVICEID;
typedef void *PRZPARAM;
#define RZ_OK 0
#define RZ_INVALID_PARAMETER 87

enum { DEV_KB, DEV_MOUSE, DEV_PAD, DEV_HEADSET, DEV_KEYPAD, DEV_LINK, DEV_COUNT };
static const int DEV_SIZE[DEV_COUNT] = {6 * 22, 9 * 7, 20, 5, 4 * 5, 5};

#define MAGIC 0x52435953u /* 'SYCR' */
typedef struct {
    uint32_t magic, version;
    volatile LONG seq[DEV_COUNT];      /* +1 a cada efeito aplicado em cada aparelho */
    uint32_t kb[6 * 22];               /* 0x00BBGGRR, como o RZCOLOR */
    uint32_t mouse[9 * 7];
    uint32_t pad[20];
    uint32_t headset[5];
    uint32_t keypad[4 * 5];
    uint32_t link[5];
    char app[260];                     /* executável do jogo */
} SHARED;

static HANDLE g_map;
static SHARED *g_mem;
static CRITICAL_SECTION g_lock;

typedef struct {
    GUID id;
    int dev, used;
    uint32_t colors[6 * 22];
} EFFECT;
#define MAX_EFFECTS 1024
static EFFECT g_fx[MAX_EFFECTS];
static LONG g_counter;

static uint32_t *dev_buf(int dev) {
    switch (dev) {
    case DEV_KB: return g_mem->kb;
    case DEV_MOUSE: return g_mem->mouse;
    case DEV_PAD: return g_mem->pad;
    case DEV_HEADSET: return g_mem->headset;
    case DEV_KEYPAD: return g_mem->keypad;
    default: return g_mem->link;
    }
}

static void open_shared(void) {
    if (g_mem) return;
    g_map = CreateFileMappingW(INVALID_HANDLE_VALUE, NULL, PAGE_READWRITE, 0, sizeof(SHARED), L"Local\\SyntraStudioChroma");
    if (!g_map) return;
    g_mem = (SHARED *)MapViewOfFile(g_map, FILE_MAP_ALL_ACCESS, 0, 0, sizeof(SHARED));
    if (!g_mem) return;
    g_mem->magic = MAGIC;
    g_mem->version = 1;
    char path[MAX_PATH] = {0};
    GetModuleFileNameA(NULL, path, MAX_PATH);
    const char *name = strrchr(path, '\\');
    strncpy(g_mem->app, name ? name + 1 : path, sizeof(g_mem->app) - 1);
}

static void apply(int dev, const uint32_t *colors) {
    if (!g_mem) open_shared();
    if (!g_mem) return;
    EnterCriticalSection(&g_lock);
    memcpy(dev_buf(dev), colors, DEV_SIZE[dev] * sizeof(uint32_t));
    InterlockedIncrement(&g_mem->seq[dev]);
    LeaveCriticalSection(&g_lock);
}

static RZRESULT finish(int dev, const uint32_t *colors, RZEFFECTID *pEffectId) {
    if (!pEffectId) { /* sem id: aplica na hora */
        apply(dev, colors);
        return RZ_OK;
    }
    EnterCriticalSection(&g_lock);
    int slot = -1;
    for (int i = 0; i < MAX_EFFECTS; i++)
        if (!g_fx[i].used) { slot = i; break; }
    if (slot < 0) slot = (int)(InterlockedIncrement(&g_counter) % MAX_EFFECTS); /* tabela cheia: reaproveita */
    EFFECT *e = &g_fx[slot];
    memset(e, 0, sizeof(*e));
    e->used = 1;
    e->dev = dev;
    e->id.Data1 = 0x53594E54u; /* 'SYNT' */
    e->id.Data2 = (unsigned short)slot;
    e->id.Data3 = (unsigned short)InterlockedIncrement(&g_counter);
    memcpy(e->colors, colors, DEV_SIZE[dev] * sizeof(uint32_t));
    *pEffectId = e->id;
    LeaveCriticalSection(&g_lock);
    return RZ_OK;
}

static void fill(uint32_t *out, int n, uint32_t c) {
    for (int i = 0; i < n; i++) out[i] = c & 0xFFFFFF;
}

/* ---------------------------------------------------------------- exportadas */
static void note(const char *what);
__declspec(dllexport) RZRESULT Init(void) { open_shared(); note("init"); return RZ_OK; }
__declspec(dllexport) RZRESULT InitSDK(void *appInfo) { (void)appInfo; open_shared(); note("init"); return RZ_OK; }
__declspec(dllexport) RZRESULT UnInit(void) { return RZ_OK; }
__declspec(dllexport) RZRESULT RegisterEventNotification(HWND h) { (void)h; return RZ_OK; }
__declspec(dllexport) RZRESULT UnregisterEventNotification(void) { return RZ_OK; }

typedef struct { int DeviceType; DWORD Connected; } DEVICE_INFO;
__declspec(dllexport) RZRESULT QueryDevice(RZDEVICEID id, DEVICE_INFO *info) {
    (void)id;
    if (!info) return RZ_INVALID_PARAMETER;
    info->DeviceType = 1; /* teclado */
    info->Connected = 1;
    return RZ_OK;
}

__declspec(dllexport) RZRESULT CreateKeyboardEffect(int type, PRZPARAM p, RZEFFECTID *pEffectId) {
    uint32_t c[6 * 22] = {0};
    const uint32_t *in = (const uint32_t *)p;
    switch (type) {
    case 0: break;                                              /* NONE */
    case 4: if (in) fill(c, 6 * 22, in[0]); break;              /* STATIC */
    case 2: if (in) memcpy(c, in, sizeof(c)); break;            /* CUSTOM: Color[6][22] */
    case 8:                                                     /* CUSTOM_KEY: Color[6][22] + Key[6][22] */
        if (in) for (int i = 0; i < 6 * 22; i++) c[i] = (in[132 + i] & 0x01000000) ? in[132 + i] : in[i];
        break;
    case 9:                                                     /* CUSTOM2: Color[8][24] + Key[6][22] */
        if (in) for (int r = 0; r < 6; r++) for (int k = 0; k < 22; k++) {
            uint32_t key = in[8 * 24 + r * 22 + k];
            c[r * 22 + k] = (key & 0x01000000) ? key : in[(r + 1) * 24 + (k + 1)];
        }
        break;
    case 1: case 3:                                             /* BREATHING/REACTIVE antigos: 1ª cor */
        if (in) fill(c, 6 * 22, in[type == 1 ? 1 : 1]);
        break;
    default: return RZ_OK;                                      /* ondas e ciclos antigos: ignora */
    }
    for (int i = 0; i < 6 * 22; i++) c[i] &= 0xFFFFFF;
    return finish(DEV_KB, c, pEffectId);
}

__declspec(dllexport) RZRESULT CreateMouseEffect(int type, PRZPARAM p, RZEFFECTID *pEffectId) {
    uint32_t c[9 * 7] = {0};
    const uint32_t *in = (const uint32_t *)p;
    if (type == 8 && in) memcpy(c, in, sizeof(c));             /* CUSTOM2: Color[9][7] */
    else if (type == 6 && in) fill(c, 9 * 7, in[1]);           /* STATIC: {LEDId, Color} */
    else if (type != 0) return RZ_OK;
    for (int i = 0; i < 9 * 7; i++) c[i] &= 0xFFFFFF;
    return finish(DEV_MOUSE, c, pEffectId);
}

__declspec(dllexport) RZRESULT CreateMousepadEffect(int type, PRZPARAM p, RZEFFECTID *pEffectId) {
    uint32_t c[20] = {0};
    const uint32_t *in = (const uint32_t *)p;
    if (type == 2 && in) memcpy(c, in, 15 * sizeof(uint32_t)); /* CUSTOM: Color[15] */
    else if (type == 6 && in) memcpy(c, in, 20 * sizeof(uint32_t)); /* CUSTOM2: Color[20] */
    else if (type == 4 && in) fill(c, 20, in[0]);              /* STATIC */
    else if (type != 0) return RZ_OK;
    for (int i = 0; i < 20; i++) c[i] &= 0xFFFFFF;
    return finish(DEV_PAD, c, pEffectId);
}

__declspec(dllexport) RZRESULT CreateHeadsetEffect(int type, PRZPARAM p, RZEFFECTID *pEffectId) {
    uint32_t c[5] = {0};
    const uint32_t *in = (const uint32_t *)p;
    if (type == 4 && in) memcpy(c, in, sizeof(c));             /* CUSTOM: Color[5] */
    else if (type == 1 && in) fill(c, 5, in[0]);               /* STATIC */
    else if (type != 0) return RZ_OK;
    for (int i = 0; i < 5; i++) c[i] &= 0xFFFFFF;
    return finish(DEV_HEADSET, c, pEffectId);
}

__declspec(dllexport) RZRESULT CreateKeypadEffect(int type, PRZPARAM p, RZEFFECTID *pEffectId) {
    uint32_t c[4 * 5] = {0};
    const uint32_t *in = (const uint32_t *)p;
    if (type == 2 && in) memcpy(c, in, sizeof(c));             /* CUSTOM: Color[4][5] */
    else if (type == 5 && in) fill(c, 20, in[0]);              /* STATIC */
    else if (type != 0) return RZ_OK;
    for (int i = 0; i < 20; i++) c[i] &= 0xFFFFFF;
    return finish(DEV_KEYPAD, c, pEffectId);
}

__declspec(dllexport) RZRESULT CreateChromaLinkEffect(int type, PRZPARAM p, RZEFFECTID *pEffectId) {
    uint32_t c[5] = {0};
    const uint32_t *in = (const uint32_t *)p;
    if (type == 1 && in) memcpy(c, in, sizeof(c));             /* CUSTOM: Color[5] */
    else if (type == 2 && in) fill(c, 5, in[0]);               /* STATIC */
    else if (type != 0) return RZ_OK;
    for (int i = 0; i < 5; i++) c[i] &= 0xFFFFFF;
    return finish(DEV_LINK, c, pEffectId);
}

/* genérico (por id de aparelho): só cor fixa, aplicada no teclado */
__declspec(dllexport) RZRESULT CreateEffect(RZDEVICEID dev, int type, PRZPARAM p, RZEFFECTID *pEffectId) {
    (void)dev;
    uint32_t c[6 * 22] = {0};
    const uint32_t *in = (const uint32_t *)p;
    if (type == 6 && in) fill(c, 6 * 22, in[1]);               /* STATIC: {LEDId, Color} */
    else if (type != 0) return RZ_OK;
    return finish(DEV_KB, c, pEffectId);
}

__declspec(dllexport) RZRESULT SetEffect(RZEFFECTID id) {
    EnterCriticalSection(&g_lock);
    for (int i = 0; i < MAX_EFFECTS; i++)
        if (g_fx[i].used && IsEqualGUID(&g_fx[i].id, &id)) {
            EFFECT e = g_fx[i];
            LeaveCriticalSection(&g_lock);
            apply(e.dev, e.colors);
            return RZ_OK;
        }
    LeaveCriticalSection(&g_lock);
    return RZ_OK;
}

__declspec(dllexport) RZRESULT DeleteEffect(RZEFFECTID id) {
    EnterCriticalSection(&g_lock);
    for (int i = 0; i < MAX_EFFECTS; i++)
        if (g_fx[i].used && IsEqualGUID(&g_fx[i].id, &id)) g_fx[i].used = 0;
    LeaveCriticalSection(&g_lock);
    return RZ_OK;
}

/* registro em %TEMP%\SyntraStudioChroma.log: o Syntra mostra se o jogo carregou a DLL e se mandou luz */
static void note(const char *what) {
    wchar_t dir[MAX_PATH], file[MAX_PATH];
    if (!GetTempPathW(MAX_PATH, dir)) return;
    wsprintfW(file, L"%sSyntraStudioChroma.log", dir);
    HANDLE f = CreateFileW(file, FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_ALWAYS, 0, NULL);
    if (f == INVALID_HANDLE_VALUE) return;
    char exe[MAX_PATH] = {0}, line[600];
    GetModuleFileNameA(NULL, exe, MAX_PATH);
    SYSTEMTIME t;
    GetLocalTime(&t);
    int n = wsprintfA(line, "%04d-%02d-%02d %02d:%02d:%02d %s %s\r\n", t.wYear, t.wMonth, t.wDay, t.wHour, t.wMinute,
                      t.wSecond, what, exe);
    DWORD w;
    WriteFile(f, line, (DWORD)n, &w, NULL);
    CloseHandle(f);
}

BOOL WINAPI DllMain(HINSTANCE h, DWORD reason, LPVOID r) {
    (void)h; (void)r;
    if (reason == DLL_PROCESS_ATTACH) {
        InitializeCriticalSection(&g_lock);
        note("carregada");
    } else if (reason == DLL_PROCESS_DETACH) {
        if (g_mem) UnmapViewOfFile(g_mem);
        if (g_map) CloseHandle(g_map);
    }
    return TRUE;
}
