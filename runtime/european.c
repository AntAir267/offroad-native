/* The European game's look (option look=european): Rage's Off-Road (2001) had other signs, paint jobs, scenery,
   movies, ambient sounds, drivers and teams; Steam gives it as a free DLC, in the game's OffRoad folder. Its program
   is another build, so this program runs with the DLC's files, from the player's own copy:

   - The game opens every file by its loose name before it looks in the .mng archives (0x506aa0) [verified:
     decompile]. port_file_redirect answers with the European file where the two archives differ, unpacked to the user
     folder's european folder the first time it is asked for, and with the DLC's own Audio and Movies files.
   - 0x5857b4 (1 here) is the program's own Redneck switch: menu colours, one more texture folder, and texts
     [verified: its 12 reads]. It is cleared.
   - The 24 drivers and 14 teams are strings in both programs, in the same order (the teams' badges have the same names
     and places in both: 0x45d2f0) [verified: the two files]. They are read from the DLC's OffroadBump.exe.

   An .mng: "ZGWH", the count, then per file its name, packed size, size and offset, zlib [verified: every file]. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <ctype.h>
#include <dirent.h>
#include <sys/stat.h>
#ifdef _WIN32
#include <direct.h>
#define mkdir(p, m) _mkdir(p)
#endif
#include <pthread.h>
#include <zlib.h>
#include "runtime.h"
#include "options.h"

#define REDNECK_SWITCH 0x5857b4
#define EXE_SIZE 1794048

typedef struct { char *name; uint32_t packed, size, at; } Entry;
typedef struct { FILE *f; Entry *e; int n; } Archive;

static int on;
static char folder[1024];           /* the European game's */
static Archive mine[2], theirs[2];  /* Main.mng, Levels.mng: this game's, the European one's */
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;

int european_look(void) { return on; }

static int by_name(const void *a, const void *b) { return strcmp(((const Entry *)a)->name, ((const Entry *)b)->name); }

static int archive_open(Archive *a, const char *path)
{
    uint32_t head[2];
    if (!(a->f = fopen(path, "rb")) || fread(head, 4, 2, a->f) != 2 || memcmp(head, "ZGWH", 4) || head[1] > 100000)
        return 0;
    a->e = calloc(head[1] ? head[1] : 1, sizeof *a->e);
    for (uint32_t i = 0; i < head[1]; i++) {
        char name[256];
        int c, n = 0;
        while ((c = fgetc(a->f)) > 0 && n < (int)sizeof name - 1)
            name[n++] = c == '\\' ? '/' : (char)tolower(c);
        name[n] = 0;
        uint32_t v[3];
        if (c != 0 || fread(v, 4, 3, a->f) != 3)
            return 0;
        a->e[a->n++] = (Entry){strdup(name), v[0], v[1], v[2]};
    }
    qsort(a->e, (size_t)a->n, sizeof *a->e, by_name);
    return 1;
}

static const Entry *find(const Archive *a, const char *name)
{
    Entry key = {(char *)name, 0, 0, 0};
    return a->n ? bsearch(&key, a->e, (size_t)a->n, sizeof *a->e, by_name) : NULL;
}

static uint8_t *packed(const Archive *a, const Entry *e)
{
    uint8_t *b = malloc(e->packed ? e->packed : 1);
    if (b && !fseek(a->f, (long)e->at, SEEK_SET) && fread(b, 1, e->packed, a->f) == e->packed)
        return b;
    free(b);
    return NULL;
}

/* `rel` under `base`, in any case; 1 with its path if it is there (as files.c's resolve_ci, which is static) */
static int find_ci(const char *base, const char *rel, char *out, size_t n)
{
    char part[256], cur[1100];
    snprintf(cur, sizeof cur, "%s", base);
    while (*rel) {
        size_t len = strcspn(rel, "/\\");
        snprintf(part, sizeof part, "%.*s", (int)len, rel);
        rel += len;
        rel += strspn(rel, "/\\");
        if (!*part)
            continue;
        size_t at = strlen(cur);
        struct stat st;
        snprintf(cur + at, sizeof cur - at, "/%s", part);
        if (!stat(cur, &st))
            continue;
        cur[at] = 0;
        DIR *d = opendir(cur);
        struct dirent *e;
        int found = 0;
        while (d && !found && (e = readdir(d)))
            if (!strcasecmp(e->d_name, part)) {
                snprintf(cur + at, sizeof cur - at, "/%s", e->d_name);
                found = 1;
            }
        if (d)
            closedir(d);
        if (!found)
            return 0;
    }
    snprintf(out, n, "%s", cur);
    return 1;
}

static int is_file(const char *path)
{
    struct stat st;
    return !stat(path, &st) && S_ISREG(st.st_mode);
}

/* the file in the user folder, unpacked if it is not there yet */
static int unpacked(int k, const char *name, const Entry *e, const uint8_t *z, char *out, size_t n)
{
    snprintf(out, n, "%s/european/%s", user_dir, name);
    struct stat st;
    if (!stat(out, &st) && (uint32_t)st.st_size == e->size)
        return 1;
    uint8_t *b = malloc(e->size ? e->size : 1);
    uLongf got = e->size;
    if (!b || uncompress(b, &got, z, e->packed) != Z_OK || got != e->size) {
        LOG(LOG_ALWAYS, "look: %s in %s can't be unpacked", name, k ? "Levels.mng" : "Main.mng");
        free(b);
        return 0;
    }
    for (char *s = out + strlen(user_dir) + 1; (s = strchr(s, '/')); s++) {
        *s = 0;
        mkdir(out, 0755);
        *s = '/';
    }
    char part[2100];
    snprintf(part, sizeof part, "%s.part", out);
    FILE *f = fopen(part, "wb");
    int ok = f && fwrite(b, 1, e->size, f) == e->size;
    if (f && fclose(f))
        ok = 0;
    free(b);
    if (ok) {
        remove(out);
        ok = !rename(part, out);
    }
    return ok;
}

int port_file_redirect(const char *rel, char *out, size_t n)
{
    if (!on)
        return 0;
    char name[256];
    size_t i = 0;
    while (!strncmp(rel, "./", 2))
        rel += 2;
    for (; rel[i] && i < sizeof name - 1; i++)
        name[i] = rel[i] == '\\' ? '/' : (char)tolower((unsigned char)rel[i]);
    name[i] = 0;
    if (!strncmp(name, "audio/", 6) || !strncmp(name, "movies/", 7))
        return find_ci(folder, rel, out, n) && is_file(out);
    /* the badges' sheets have an "a" more in this program */
    if (!strncmp(name, "textures/badges_", 16) && name[16] && name[17] == 'a')
        memmove(name + 17, name + 18, strlen(name + 18) + 1);
    int found = 0;
    pthread_mutex_lock(&lock);
    for (int k = 0; k < 2 && !found; k++) {
        const Entry *t = find(&theirs[k], name), *m = t ? find(&mine[k], name) : NULL;
        if (!t)
            continue;
        uint8_t *a = packed(&theirs[k], t), *b = m && m->packed == t->packed && m->size == t->size ? packed(&mine[k], m) : NULL;
        if (a && !(b && !memcmp(a, b, t->packed)))
            found = unpacked(k, name, t, a, out, n);
        free(a);
        free(b);
    }
    pthread_mutex_unlock(&lock);
    return found;
}

/* `count` strings one after the other, zero padded to 4 bytes, from the European program into this one's places */
static void names(const uint8_t *exe, uint32_t from, uint32_t to, int count)
{
    for (; count; count--) {
        const char *s = (const char *)exe + from;
        size_t len = strnlen(s, 32), room = strnlen(gstr(to), 32) / 4 * 4 + 4;
        char t[33];
        memcpy(t, s, len);
        t[len] = 0;
        char *space = strchr(t, ' ');
        if (len >= room && space)           /* "D. Gallagher" is one letter too long: without its space */
            memmove(space, space + 1, strlen(space));
        for (size_t i = 0; i < room; i++)
            W8(to + (uint32_t)i, i < strlen(t) && i < room - 1 ? (uint8_t)t[i] : 0);
        from += (uint32_t)(len / 4 * 4 + 4);
        to += (uint32_t)room;
    }
}

static int european_files(const char *dir)
{
    char path[1100];
    if (!dir || !*dir || !find_ci(dir, "Main.mng", path, sizeof path) || !find_ci(dir, "OffroadBump.exe", path, sizeof path))
        return 0;
    snprintf(folder, sizeof folder, "%s", dir);
    return 1;
}

/* the option's folder, the DLC's place in the game's folder, or in a Steam library's copy of the game */
static int find_folder(void)
{
    char dir[1024];
    if (european_files(option_str("european_files", "")))
        return 1;
    if (find_ci(game_dir, "OffRoad", dir, sizeof dir) && european_files(dir))
        return 1;
    const char *home = getenv("HOME");
    static const char *const steam[] = {".local/share/Steam", ".steam/steam", ".var/app/com.valvesoftware.Steam/.local/share/Steam"};
    for (size_t i = 0; home && i < sizeof steam / sizeof *steam; i++) {
        char path[1100], line[1100];
        snprintf(path, sizeof path, "%s/%s/steamapps/libraryfolders.vdf", home, steam[i]);
        FILE *f = fopen(path, "r");
        int found = 0;
        while (f && !found && fgets(line, sizeof line, f)) {
            char lib[700];
            if (sscanf(line, " \"path\" \"%699[^\"]\"", lib) != 1)
                continue;
            snprintf(dir, sizeof dir, "%s/steamapps/common/Off-Road Redneck Racing/OffRoad", lib);
            found = european_files(dir);
        }
        if (f)
            fclose(f);
        if (found)
            return 1;
    }
    return 0;
}

/* is the European game there: the menu's Look row */
int european_found(void)
{
    static int found = -1;
    if (found < 0)
        found = on || find_folder();
    return found;
}

void european_init(void)
{
    if (strcasecmp(option_str("look", "redneck"), "european"))
        return;
    if (!european_found()) {
        LOG(LOG_ALWAYS, "look: no European game found (Steam's free DLC, in the game's OffRoad folder; or option european_files): the Redneck look stays");
        return;
    }
    static const char *const archive[2] = {"Main.mng", "Levels.mng"};
    char path[1100];
    for (int k = 0; k < 2; k++)
        if (!find_ci(game_dir, archive[k], path, sizeof path) || !archive_open(&mine[k], path) ||
            !find_ci(folder, archive[k], path, sizeof path) || !archive_open(&theirs[k], path)) {
            LOG(LOG_ALWAYS, "look: %s can't be read: the Redneck look stays", archive[k]);
            return;
        }
    uint8_t *exe = malloc(EXE_SIZE + 1);
    FILE *f = find_ci(folder, "OffroadBump.exe", path, sizeof path) ? fopen(path, "rb") : NULL;
    if (exe && f && fread(exe, 1, EXE_SIZE + 1, f) == EXE_SIZE && !memcmp(exe + 0x197080, "McCulloch", 10)) {
        names(exe, 0x19938c, 0x599ea4, 24);
        names(exe, 0x197080, 0x597ac0, 14);
    } else
        LOG(LOG_ALWAYS, "look: another OffroadBump.exe: the drivers and teams keep their Redneck names");
    if (f)
        fclose(f);
    free(exe);
    W8(REDNECK_SWITCH, 0);
    on = 1;
    LOG(LOG_ALWAYS, "look: european, from %s", folder);
}
