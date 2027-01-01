/* Lets an unmodified router read its graph from the store all the graphs share.
 *
 * serve.py (beside this file) preloads it (LD_PRELOAD) and names three files in the environment:
 *   RM_GRAPH_FILE   the empty stand-in the router's config names as its tiles.tar
 *   RM_GRAPH_MAP    which runs of the store's pages make up this graph, in order (serve.py has the
 *                   format)
 *   RM_GRAPH_STORE  the store
 * When the router maps the stand-in, it gets those runs of the store laid end to end instead. The
 * router maps its graph several times for each worker; every call gets the same read-only
 * mapping, which is never removed, so the count of mappings is the graph's own number of runs.
 * Anything else the process maps goes straight to the kernel, and so does everything when the
 * variables are not set.
 *
 * Any problem (a file that does not fit, too many mappings for the kernel) ends the process with a
 * line that says why. It never returns an error: Valhalla would carry on with an empty graph.
 * It must not call munmap by name while it holds the lock, since that is the function below (a
 * first version hung that way).
 *
 * Built by scripts/build_shared_graph_library.sh; sharedgraph.so is committed, so no server
 * needs a compiler.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>

#define PAGE 4096u
#define RUNS_AT 112u /* the header's size, serve.py's HEADER */

/* The source this was built from, so a test can tell a library that was not rebuilt. */
const char rm_source[] __attribute__((used)) = "sharedgraph-source:" SOURCE_SHA256;

struct header { /* the start of a .map file */
	char magic[8];
	uint64_t pages, runs, samples, store_pages;
};
struct run {
	uint64_t at, pages;
};

static struct stat standin;
static int enabled;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static void *graph;
static size_t graph_size;

static void *kernel_mmap(void *a, size_t n, int prot, int flags, int fd, off_t at)
{
	return (void *)syscall(SYS_mmap, a, n, prot, flags, fd, at);
}

static _Noreturn void stop(const char *what, const char *why)
{
	dprintf(2, "sharedgraph: %s: %s; the router stops\n", what, why);
	_exit(70);
}

static int open_or_stop(const char *path, struct stat *st)
{
	int fd = open(path, O_RDONLY | O_CLOEXEC);
	if (fd < 0 || fstat(fd, st))
		stop(path, strerror(errno));
	return fd;
}

static void lay_out(const char *map_path, const char *store_path, size_t size)
{
	struct stat map_st, store_st;
	int map_fd = open_or_stop(map_path, &map_st), store_fd = open_or_stop(store_path, &store_st);
	const struct header *h = kernel_mmap(0, map_st.st_size, PROT_READ, MAP_PRIVATE, map_fd, 0);
	if ((void *)h == MAP_FAILED)
		stop(map_path, strerror(errno));
	if ((size_t)map_st.st_size < RUNS_AT || memcmp(h->magic, "RMGRAPH1", 8) ||
	    h->runs > (map_st.st_size - RUNS_AT) / sizeof(struct run) || h->pages != size / PAGE ||
	    h->store_pages != (uint64_t)store_st.st_size / PAGE || size % PAGE)
		stop(map_path, "it does not fit the store or the stand-in");
	char *base = kernel_mmap(0, size, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0);
	if (base == MAP_FAILED)
		stop(map_path, strerror(errno));
	const struct run *r = (const struct run *)((const char *)h + RUNS_AT);
	uint64_t done = 0;
	for (uint64_t i = 0; i < h->runs; i++) {
		if (r[i].pages > h->pages - done || r[i].at > h->store_pages || r[i].pages > h->store_pages - r[i].at)
			stop(map_path, "a run lies outside the store or the graph");
		if (kernel_mmap(base + done * PAGE, r[i].pages * PAGE, PROT_READ, MAP_SHARED | MAP_FIXED,
				store_fd, r[i].at * PAGE) == MAP_FAILED)
			stop(map_path, errno == ENOMEM ? "no memory, or more mappings than the kernel allows (vm.max_map_count)"
						       : strerror(errno));
		done += r[i].pages;
	}
	if (done != h->pages)
		stop(map_path, "its runs do not make up the whole graph");
	syscall(SYS_munmap, h, map_st.st_size);
	close(map_fd);
	close(store_fd);
	graph = base;
	graph_size = size;
}

__attribute__((constructor)) static void start(void)
{
	const char *file = getenv("RM_GRAPH_FILE");
	if (!file)
		return;
	if (!getenv("RM_GRAPH_MAP") || !getenv("RM_GRAPH_STORE"))
		stop(file, "RM_GRAPH_MAP and RM_GRAPH_STORE must be set too");
	if (stat(file, &standin))
		stop(file, strerror(errno));
	enabled = 1;
}

void *mmap(void *a, size_t n, int prot, int flags, int fd, off_t at)
{
	struct stat st;
	if (!enabled || fd < 0 || fstat(fd, &st) || st.st_ino != standin.st_ino || st.st_dev != standin.st_dev)
		return kernel_mmap(a, n, prot, flags, fd, at);
	if (a || at || prot != PROT_READ || n != (size_t)st.st_size)
		stop("RM_GRAPH_FILE", "mapped in a way this library does not know");
	pthread_mutex_lock(&lock);
	if (!graph)
		lay_out(getenv("RM_GRAPH_MAP"), getenv("RM_GRAPH_STORE"), n);
	pthread_mutex_unlock(&lock);
	return graph;
}

void *mmap64(void *a, size_t n, int prot, int flags, int fd, off_t at) __attribute__((alias("mmap")));

int munmap(void *a, size_t n)
{
	if (a && a == graph && n == graph_size)
		return 0;
	return (int)syscall(SYS_munmap, a, n);
}
