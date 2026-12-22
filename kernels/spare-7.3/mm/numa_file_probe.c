// SPDX-License-Identifier: GPL-2.0
/*
 * Per file mapping of one process: pages touched and written since the last
 * read, resident pages. Each read of sample is one pass.
 *
 *   echo PID > /sys/kernel/debug/numa_file_probe/pid
 *   cat /sys/kernel/debug/numa_file_probe/sample
 */
#include <linux/debugfs.h>
#include <linux/mm.h>
#include <linux/pagewalk.h>
#include <linux/sched/mm.h>
#include <linux/seq_file.h>

struct fprobe_count {
	unsigned long young, dirty, present;
};

static u32 fprobe_pid;

static int fprobe_pte(pte_t *ptep, unsigned long addr, unsigned long next,
		      struct mm_walk *walk)
{
	struct vm_area_struct *vma = walk->vma;
	struct fprobe_count *c = walk->private;
	pte_t pte = ptep_get(ptep);
	struct folio *folio;

	if (!pte_present(pte))
		return 0;
	folio = vm_normal_folio(vma, addr, pte);
	/* private copies are not the file */
	if (!folio || folio_test_anon(folio))
		return 0;

	c->present++;
	if (ptep_test_and_clear_young(vma, addr, ptep))
		c->young++;
	if (pte_dirty(pte)) {
		/* the folio keeps the dirty state, as zap does */
		folio_mark_dirty(folio);
		pte = ptep_modify_prot_start(vma, addr, ptep);
		ptep_modify_prot_commit(vma, addr, ptep, pte, pte_mkclean(pte));
		c->dirty++;
	}
	return 0;
}

static const struct mm_walk_ops fprobe_walk_ops = {
	.pte_entry = fprobe_pte,
	.walk_lock = PGWALK_RDLOCK,
};

static void fprobe_show_vma(struct seq_file *s, struct vm_area_struct *vma)
{
	struct fprobe_count c = {};

	walk_page_vma(vma, &fprobe_walk_ops, &c);
	if (!c.present)
		return;

	seq_printf(s, "%lx %lx %lu %lu %lu ", vma->vm_start, vma->vm_end,
		   c.young, c.dirty, c.present);
	seq_file_path(s, vma->vm_file, "\n");
	seq_putc(s, '\n');
}

static int fprobe_sample_show(struct seq_file *s, void *unused)
{
	struct task_struct *task;
	struct vm_area_struct *vma;
	struct mm_struct *mm;
	struct vma_iterator vmi;

	task = find_get_task_by_vpid(READ_ONCE(fprobe_pid));
	if (!task)
		return -ESRCH;
	mm = get_task_mm(task);
	put_task_struct(task);
	if (!mm)
		return -ESRCH;

	mmap_read_lock(mm);
	vma_iter_init(&vmi, mm, 0);
	for_each_vma(vmi, vma) {
		if (vma->vm_file)
			fprobe_show_vma(s, vma);
		cond_resched();
	}
	mmap_read_unlock(mm);
	mmput(mm);
	return 0;
}

/* a retried show would run a second pass: one big buffer up front */
static int fprobe_sample_open(struct inode *inode, struct file *file)
{
	return single_open_size(file, fprobe_sample_show, NULL, SZ_1M);
}

static const struct file_operations fprobe_sample_fops = {
	.owner = THIS_MODULE,
	.open = fprobe_sample_open,
	.read = seq_read,
	.llseek = seq_lseek,
	.release = single_release,
};

static int __init fprobe_init(void)
{
	struct dentry *dir = debugfs_create_dir("numa_file_probe", NULL);

	debugfs_create_u32("pid", 0600, dir, &fprobe_pid);
	debugfs_create_file("sample", 0400, dir, NULL, &fprobe_sample_fops);
	return 0;
}
late_initcall(fprobe_init);
