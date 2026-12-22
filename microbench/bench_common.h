#define _GNU_SOURCE
#include <assert.h>
#include <numa.h>
#include <pthread.h>
#include <sched.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

/* <bench> <mmap|madvise> [threads]: SPARe replicates an area through a flag of
 * mmap, Carrefour through madvise. Settings, from the environment:
 *   REPLICATION=1  replicate the area
 *   NNODES=n       threads on every cpu of n nodes
 *   ROUNDS=n       default 20
 *   CSV_DIR        where the csv goes */

#define PAGE_SIZE 4096
#define MAP_REPL 0x200000
#define MADV_REPLICATE 63

static const char *method;
static int carrefour;
static int repl_enabled;

static char *array;
static size_t size = 128UL << 20;

static unsigned int nsockets;
static unsigned int active_nodes; /* that have threads */
static unsigned int nthreads;
static int rounds;
static pthread_barrier_t barrier;

static int env_int(const char *name, int unset) {
  const char *value = getenv(name);
  return value ? atoi(value) : unset;
}

static void common_init(int argc, char **argv) {
  if (argc < 2 || (strcmp(argv[1], "mmap") && strcmp(argv[1], "madvise"))) {
    fprintf(stderr, "Usage: %s <mmap|madvise> [threads]\n", argv[0]);
    exit(EXIT_FAILURE);
  }
  method = argv[1];
  carrefour = strcmp(method, "madvise") == 0;
  repl_enabled = env_int("REPLICATION", 0);
  rounds = env_int("ROUNDS", 20);

  nsockets = (unsigned int)numa_num_configured_nodes();
  active_nodes = (unsigned int)env_int("NNODES", (int)nsockets);
  nthreads = argc > 2 ? (unsigned int)atoi(argv[2])
                      : (unsigned int)sysconf(_SC_NPROCESSORS_ONLN) / nsockets *
                            active_nodes;
  assert(active_nodes >= 1 && active_nodes <= nsockets && nthreads >= 1);
  pthread_barrier_init(&barrier, NULL, nthreads);
}

static FILE *csv_open(const char *name, const char *metric) {
  const char *dir = getenv("CSV_DIR");
  char path[512];
  snprintf(path, sizeof(path), "%s/%s_%s_repl_%d_%u.csv", dir ? dir : ".", name,
           method, repl_enabled, nthreads);
  FILE *csv = fopen(path, "w");
  if (!csv) {
    perror(path);
    exit(EXIT_FAILURE);
  }
  fprintf(csv, "round,%s,tag\n", metric);
  return csv;
}

static void csv_write(FILE *csv, int round, double value, const char *tag) {
  fprintf(csv, "%d,%.6f,%s\n", round, value, tag);
  printf("%d %.6f %s\n", round, value, tag);
}

/* pages Carrefour has replicated, or given up on, since boot */
static unsigned long carrefour_pages(void) {
  FILE *f = fopen("/proc/carrefour_replication_stats", "r");
  char line[256];
  unsigned long n, total = 0;
  assert(f);
  while (fgets(line, sizeof(line), f)) {
    if (sscanf(line, "[GLOBAL] Number of replicated pages: %lu", &n) == 1)
      total += n;
    if (sscanf(line, "[GLOBAL] Number of ignored orders: %lu", &n) == 1)
      total += n;
  }
  fclose(f);
  return total;
}

/* Carrefour's madvise only queues the work: wait until every page is done */
static void carrefour_replicate(void) {
  unsigned long end = carrefour_pages() + size / PAGE_SIZE;
  int ret = madvise(array, size, MADV_REPLICATE);
  assert(ret == 0);
  while (carrefour_pages() < end)
    usleep(500);
}

/* map the area, write every page once, and have it replicated */
static void map_area(void) {
  int flags = MAP_ANONYMOUS | MAP_PRIVATE;
  if (repl_enabled && !carrefour)
    flags |= MAP_REPL;
  array = mmap(NULL, size, PROT_READ | PROT_WRITE, flags, -1, 0);
  assert(array != MAP_FAILED);
  for (size_t i = 0; i < size; i += PAGE_SIZE)
    array[i] = 1;
  if (repl_enabled && carrefour)
    carrefour_replicate();
}

static void read_area(void) {
  for (size_t i = 0; i < size; i += PAGE_SIZE)
    (void)*(volatile char *)&array[i];
}

/* thread t goes to node t % active_nodes, on the next cpu of that node */
static void pin_thread(unsigned int t) {
  struct bitmask *cpus = numa_allocate_cpumask();
  numa_node_to_cpus((int)(t % active_nodes), cpus);
  unsigned int skip = t / active_nodes, cpu = 0;
  while (!numa_bitmask_isbitset(cpus, cpu) || skip--)
    cpu++;
  numa_free_cpumask(cpus);

  cpu_set_t mask;
  CPU_ZERO(&mask);
  CPU_SET(cpu, &mask);
  int ret = sched_setaffinity(0, sizeof(mask), &mask);
  assert(ret == 0);
}

static void run_threads(void *worker(void *)) {
  pthread_t threads[nthreads];
  for (unsigned long t = 0; t < nthreads; t++) {
    int ret = pthread_create(&threads[t], NULL, worker, (void *)t);
    assert(ret == 0);
  }
  for (unsigned int t = 0; t < nthreads; t++)
    pthread_join(threads[t], NULL);
}

/* read the area from every thread, all of them alive until the last is done */
static void *reader(void *arg) {
  pin_thread((unsigned int)(unsigned long)arg);
  read_area();
  pthread_barrier_wait(&barrier);
  return NULL;
}

static inline double now_ms(void) {
  struct timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return (double)t.tv_sec * 1e3 + (double)t.tv_nsec / 1e6;
}
