/*
   cobul: tracing, pausing and editing a running COBOL program.

   This file is the runtime half of the -fcobul compiler flag; SPEC.md in
   the top directory says what it must do.  Code generated with -fcobul
   calls the cob_cobul_xxx functions at program start and end, at paragraph
   starts, around PERFORM and GO TO, and after external operations.  Here
   those calls are turned into events, written to a trace file
   (COBUL_TRACE) and/or reported to a controller over a Unix socket
   (COBUL_CTL), which may read and change the program's variables while
   the program waits.

   Nothing in this file runs unless one of the COBUL_ environment variables
   is set: cob_cobul_register then leaves the program's "on" switch at 0
   and the generated code skips every call.

   This file is part of the cobul fork of GnuCOBOL 3.2.0 and is distributed
   under the same terms as the GnuCOBOL runtime library (GNU Lesser General
   Public License, version 3 or later).
*/

#include "config.h"

#include <stdio.h>
#include <stdlib.h>
#include <stdarg.h>
#include <string.h>
#include <ctype.h>
#ifdef	HAVE_STRINGS_H
#include <strings.h>
#endif
#include <errno.h>
#include <math.h>
#ifdef	HAVE_UNISTD_H
#include <unistd.h>
#endif

#ifndef	_WIN32
#include <signal.h>
#include <setjmp.h>
#include <pthread.h>
#include <fcntl.h>
#include <sys/types.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <sys/select.h>
#define COBUL_HAVE_SOCKET	1
#endif

/* include decimal definitions, allowing their use in common.h later */
#ifdef	HAVE_GMP_H
#include <gmp.h>
#elif defined HAVE_MPIR_H
#include <mpir.h>
#else
#error either HAVE_GMP_H or HAVE_MPIR_H needs to be defined
#endif

/* include internal and external libcob definitions, forcing exports */
#define	COB_LIB_EXPIMP
#include "coblocal.h"

#define COBUL_MAX_DIMS		8
#define COBUL_EXIT_CTL		97	/* controller lost, or "kill" */
#define COBUL_EXIT_LIMIT	98	/* COBUL_MAX_EVENTS reached */
#define COBUL_EXIT_TAPE		96	/* the tape ended or does not fit */

/* kinds of external operation, the bits of COBUL_TAPE_OPS */
#define TAPE_CALL		1
#define TAPE_FILE		2
#define TAPE_ACCEPT		4

/* event types, also the bits of the stop mask */
#define EV_PROG_ENTER		0x01
#define EV_BOUNDARY		0x02
#define EV_PROG_EXIT		0x04
#define EV_EXTERNAL		0x08
#define EV_PENDING		0x10	/* before an external operation */
#define EV_DECISION		0x20
#define EV_ANCHOR		0x40	/* a probe's anchor (-fcobul-probes) */
#define EV_UNIT			0x80	/* a proxy waits for its next unit */

/* what kind of external operation a pending stop is about */
#define PEND_NONE		0
#define PEND_FILE		1
#define PEND_CALL		2
#define PEND_CALL_HANDLED	3	/* CALL with ON EXCEPTION */
#define PEND_ACCEPT		4

/* boundary kinds */
#define K_NONE			0
#define K_PERFORM		1
#define K_GOTO			2
#define K_GOTO_ALTERED		3
#define K_FALL			4
#define K_RETURN		5

static const char * const kind_names[] = {
	"", "perform", "goto", "goto", "fall_through", "return"
};
static const char * const how_names[] = {
	"end_of_program", "goback", "exit_program", "stop_run", "abend",
	"blocked_io"
};
#define HOW_BLOCKED_IO		5
static const char * const file_ops[] = {
	"OPEN", "CLOSE", "READ", "WRITE", "REWRITE", "DELETE", "START", "READ"
};

/* string builder */
struct sb {
	char	*s;
	size_t	n;
	size_t	cap;
};

/* an open PERFORM */
struct pframe {
	int		from_para;	/* paragraph holding the PERFORM */
	unsigned int	stmt;		/* the PERFORM statement */
	const char	*ends_at;	/* last paragraph or section of the range */
};

/* one running program (a program is entered once per CALL) */
struct act {
	cob_cobul_prog	*p;
	int		cur_para;
	int		pend;		/* K_xxx recorded just before a jump */
	unsigned int	pend_stmt;
	int		pend_flags;
	int		how;
	int		depth;		/* open PERFORMs */
	int		at_entry;	/* no paragraph started yet */
	struct pframe	*frames;
	int		frames_alloc;
	int		supplied;	/* the operation's result was supplied */
	int		supplied_rc;
	int		tape_no;	/* the tape entry it was supplied from */
	char		*sup_fields;	/* "fields" of the supplied result, as JSON */
	int		rec_real;	/* a real CALL that the tape records */
	/* CALL in progress */
	int		call_pending;
	int		call_entered;
	int		call_nargs;
	unsigned int	call_stmt;
	char		*call_name;
	cob_field	**call_fields;
	char		**call_before;
};

/* a copy of one level 01 item, to find what changed */
struct snap {
	unsigned char	*addr;
	unsigned char	*copy;
	int		size;
};

#define SNAP_TRACE	0
#define SNAP_CTL	1

/* runtime data of a registered program */
struct prog_rt {
	cob_cobul_prog	*p;
	struct prog_rt	*next;
	struct snap	*snap[2];
	int		active;		/* times on the act stack */
	unsigned char	*ndims;				/* per field */
	int		(*dims)[COBUL_MAX_DIMS];	/* fields with OCCURS */
	/* "stops" quiet: decisions reported without their parts */
	int		quiet_gen;
	const struct quiet	*quiet;
};

/* The decisions of one program that the controller wants without the
   values they compared ("quiet" of "stops") */
struct quiet {
	struct quiet	*next;
	char		*prog;
	unsigned char	*ids;
	int		n;
};

/* JSON value, as parsed from a controller command */
enum jtype { J_NULL, J_BOOL, J_NUM, J_STR, J_ARR, J_OBJ };
struct jv {
	enum jtype	t;
	int		b;
	char		*s;	/* J_STR: bytes; J_NUM: its text */
	size_t		len;
	struct jv	**items;
	char		**keys;
	int		n;
};

static struct {
	int		inited;
	int		enabled;
	int		dead;		/* run is ending: no more events */
	int		in_signal;
	int		hello_sent;
	/* stage 2: copies */
	int		is_copy;	/* this process is a copy */
	int		allow_io;	/* a copy may do real file operations */
	int		copy_mark;	/* the mark it was started from */
	long		copy_of;	/* pid of the run that was marked */
	int		mark_seq;
	char		*ctl_path;
	/* the stop the program is at, for "finish" */
	unsigned int	ls_type;
	int		ls_kind;
	int		ls_level;
	int		ls_depth;
	/* "finish" in progress */
	int		fin_on;
	int		fin_level;
	int		fin_depth;
	int		fin_by_perform;
	/* stage 3: the result the controller supplied at a pending stop */
	struct jv	*supply;
	/* events kept for the next stop instead of being stops themselves */
	unsigned int	collect_mask;
	int		ncollected;
	int		collect_dropped;
	FILE		*trace;
	int		trace_state;	/* COBUL_TRACE_STATE=changes */
	int		fd;		/* controller socket, -1: none */
	unsigned long	seq;
	unsigned long	max_events;
	unsigned long	nstops;
	int		edited;
	/* stops */
	unsigned int	stop_mask;
	char		**stop_paras;
	int		nstop_paras;
	int		open_performs;	/* add open_performs to boundaries */
	char		*run_to;
	/* controller input */
	char		*rbuf;
	size_t		rlen;
	size_t		rcap;
	/* "then" of the rerun that started this copy: commands it does by
	   itself, without a reply to each */
	struct jv	*script;
	int		script_pos;
	struct quiet	*quiets;
	int		quiet_gen;
	/* "stops" args: the longest argument value that is reported */
	size_t		args_max;
} g = { 0, 0, 0, 0, 0,
	0, 0, 0, 0, 0, NULL, 0, 0, 0, 0, 0, 0, 0, 0,
	NULL, 0, 0, 0, NULL, 0, -1, 0, 0, 0, 0,
	EV_PROG_ENTER | EV_BOUNDARY | EV_PROG_EXIT, NULL, 0, 0, NULL,
	NULL, 0, 0 };

/* "stops" anchors: the anchors that are stops (none: all, when
   "anchor" is one of the events) */
static int		*stop_anchors = NULL;
static int		nstop_anchors = 0;

/* "stops" context: the parts of one program's storage of which every
   collected event says what is in those that changed since the event
   before it.  What a run does to them can be followed so without a stop
   and without the values of all items at every boundary. */
struct ctx_part {
	int		field;		/* item it is in, at its first occurrence */
	int		off;
	int		size;
	int		known;		/* was has what was said last */
	unsigned char	*was;
};
static struct {
	char		*prog;		/* NULL: not asked for */
	struct ctx_part	*parts;
	int		n;
} context = { NULL, NULL, 0 };

/* The tape: the results of external operations, one a line, taken in
   order (COBUL_TAPE) and written as they happen (COBUL_TAPE_OUT). */
static struct {
	int		on;		/* COBUL_TAPE was given */
	struct jv	**items;
	int		n;
	int		pos;		/* entries taken */
	struct jv	*entry;		/* its first line when that is
					   {"op":"entry"}: the entry values */
	FILE		*out;		/* COBUL_TAPE_OUT */
	unsigned int	ops;		/* TAPE_xxx the tape is for */
	char		**calls;	/* COBUL_TAPE_CALLS: names, '*' allowed */
	int		ncalls;
	int		inside;		/* real CALLs under way that it records */
	int		lenient;	/* "answers": an entry that does not fit,
					   or none left, is the result below */
	char		*otherwise;
	struct jv	*by_text;	/* ... for CALLs known by their first
					   argument */
	char		**ends;		/* "answers": CALLs that do not return */
	int		nends;
	struct jv	*rules;		/* "answers": items of what a file
					   statement gives that hold what
					   other items hold then */
} tape = { 0, NULL, 0, 0, NULL, NULL, 0, NULL, 0, 0, 0, NULL, NULL, NULL, 0,
	   NULL };

/* what went wrong in the commands of "then", for the next stop */
static struct sb	script_errors = { NULL, 0, 0 };

/* the entry values the controller set, for the tape being written */
static struct sb	tape_sets = { NULL, 0, 0 };
static char		*tape_sets_prog = NULL;

/* more to say in the trace's last line when cobul ends the run */
static char		*end_detail = NULL;

static struct sb	collected = { NULL, 0, 0 };	/* JSON, comma separated */
#define COBUL_MAX_COLLECTED	200000

static struct act	*acts = NULL;
static int		nacts = 0;
static int		acts_alloc = 0;
static struct prog_rt	*progs = NULL;

/* a mark: a paused child process holding the program's state */
struct mark {
	int		id;
	int		fd;	/* socket to the paused process */
	long		pid;
	struct mark	*next;
};
static struct mark	*marks = NULL;

static void	copy_exit (const int status) COB_A_NORETURN;
static void	marks_release (const int wait);

static void	cobul_end_run (const int status, const char *how) COB_A_NORETURN;
static void	tape_load (const char *path);
static void	tape_set_ops (const char *s);
static void	tape_set_calls (const char *s);
static void	tape_note_set (const struct jv *cmd, const struct jv *name);
static void	tape_entry_flush (void);
static void	tape_entry_values (void);
static void	tape_stop (const struct sb *b, const char *how, const char *why);
static void	sb_jv (struct sb *b, const struct jv *v);

/* ---------------------------------------------------------------- */
/* memory and strings                                                */
/* ---------------------------------------------------------------- */

static void *
xmalloc (const size_t n)
{
	void *p = calloc (1, n ? n : 1);
	if (!p) {
		fprintf (stderr, "cobul: out of memory\n");
		_exit (COBUL_EXIT_CTL);
	}
	return p;
}

static void *
xrealloc (void *old, const size_t n)
{
	void *p = realloc (old, n ? n : 1);
	if (!p) {
		fprintf (stderr, "cobul: out of memory\n");
		_exit (COBUL_EXIT_CTL);
	}
	return p;
}

static char *
xstrdup (const char *s)
{
	size_t	n = strlen (s) + 1;
	char	*p = xmalloc (n);
	memcpy (p, s, n);
	return p;
}

static void
sb_need (struct sb *b, const size_t more)
{
	if (b->n + more + 1 > b->cap) {
		b->cap = (b->n + more + 1) * 2 + 64;
		b->s = xrealloc (b->s, b->cap);
	}
}

static void
sb_putc (struct sb *b, const int c)
{
	sb_need (b, 1);
	b->s[b->n++] = (char)c;
	b->s[b->n] = 0;
}

static void
sb_put (struct sb *b, const char *s)
{
	size_t n = strlen (s);
	sb_need (b, n);
	memcpy (b->s + b->n, s, n);
	b->n += n;
	b->s[b->n] = 0;
}

static void
sb_printf (struct sb *b, const char *fmt, ...)
{
	char	tmp[256];
	va_list	ap;
	int	n;

	va_start (ap, fmt);
	n = vsnprintf (tmp, sizeof (tmp), fmt, ap);
	va_end (ap);
	if (n < 0) {
		return;
	}
	if ((size_t)n < sizeof (tmp)) {
		sb_put (b, tmp);
		return;
	}
	sb_need (b, (size_t)n);
	va_start (ap, fmt);
	vsnprintf (b->s + b->n, (size_t)n + 1, fmt, ap);
	va_end (ap);
	b->n += (size_t)n;
}

static void
sb_free (struct sb *b)
{
	free (b->s);
	b->s = NULL;
	b->n = b->cap = 0;
}

/* A JSON string with one character per byte.  Bytes that are not
   printable ASCII are written as \u00XX, so the text is plain ASCII and
   a reader gets the byte value back as the code point. */
static void
sb_json_bytes (struct sb *b, const unsigned char *s, const size_t n)
{
	static const char hex[] = "0123456789abcdef";
	size_t	i;

	sb_need (b, n + 2);
	sb_putc (b, '"');
	for (i = 0; i < n; i++) {
		const unsigned char c = s[i];
		if (c == '"' || c == '\\') {
			sb_putc (b, '\\');
			sb_putc (b, c);
		} else if (c < 0x20 || c > 0x7e) {
			sb_put (b, "\\u00");
			sb_putc (b, hex[c >> 4]);
			sb_putc (b, hex[c & 15]);
		} else {
			sb_putc (b, c);
		}
	}
	sb_putc (b, '"');
}

static void
sb_json_str (struct sb *b, const char *s)
{
	if (!s) {
		sb_put (b, "null");
	} else {
		sb_json_bytes (b, (const unsigned char *)s, strlen (s));
	}
}

static void
sb_hex (struct sb *b, const unsigned char *s, const size_t n)
{
	static const char hex[] = "0123456789ABCDEF";
	size_t	i;

	sb_putc (b, '"');
	for (i = 0; i < n; i++) {
		sb_putc (b, hex[s[i] >> 4]);
		sb_putc (b, hex[s[i] & 15]);
	}
	sb_putc (b, '"');
}

static const char *
base_name (const char *path)
{
	const char *p;

	if (!path) {
		return "";
	}
	p = strrchr (path, '/');
	return p ? p + 1 : path;
}

/* name against a pattern in which '*' stands for any characters;
   letters compare without regard to case */
static int
glob_match (const char *pat, const char *s)
{
	while (*pat) {
		if (*pat == '*') {
			while (*pat == '*') {
				pat++;
			}
			if (!*pat) {
				return 1;
			}
			for (; *s; s++) {
				if (glob_match (pat, s)) {
					return 1;
				}
			}
			return 0;
		}
		if (toupper ((unsigned char)*pat) != toupper ((unsigned char)*s)) {
			return 0;
		}
		pat++;
		s++;
	}
	return *s == 0;
}

static int
name_eq (const char *a, const char *b)
{
	if (!a || !b) {
		return 0;
	}
	for (; *a && *b; a++, b++) {
		if (toupper ((unsigned char)*a) != toupper ((unsigned char)*b)) {
			return 0;
		}
	}
	return *a == *b;
}

/* ---------------------------------------------------------------- */
/* JSON reader (controller commands)                                 */
/* ---------------------------------------------------------------- */

static void
jv_free (struct jv *v)
{
	int	i;

	if (!v) {
		return;
	}
	for (i = 0; i < v->n; i++) {
		jv_free (v->items[i]);
		if (v->keys) {
			free (v->keys[i]);
		}
	}
	free (v->items);
	free (v->keys);
	free (v->s);
	free (v);
}

static void
j_skip (const char **pp)
{
	while (**pp == ' ' || **pp == '\t' || **pp == '\r' || **pp == '\n') {
		(*pp)++;
	}
}

static int
j_hex4 (const char *p, unsigned int *out)
{
	unsigned int	v = 0;
	int		i;

	for (i = 0; i < 4; i++) {
		const int c = (unsigned char)p[i];
		v <<= 4;
		if (c >= '0' && c <= '9') {
			v |= (unsigned int)(c - '0');
		} else if (c >= 'a' && c <= 'f') {
			v |= (unsigned int)(c - 'a' + 10);
		} else if (c >= 'A' && c <= 'F') {
			v |= (unsigned int)(c - 'A' + 10);
		} else {
			return 0;
		}
	}
	*out = v;
	return 1;
}

/* A string becomes bytes: each character must fit one byte. */
static char *
j_string (const char **pp, size_t *len)
{
	const char	*p = *pp;
	struct sb	b = { NULL, 0, 0 };

	if (*p != '"') {
		return NULL;
	}
	p++;
	sb_need (&b, 1);
	b.s[0] = 0;
	while (*p && *p != '"') {
		unsigned int	c = (unsigned char)*p++;
		if (c == '\\') {
			c = (unsigned char)*p++;
			switch (c) {
			case 'n': c = '\n'; break;
			case 't': c = '\t'; break;
			case 'r': c = '\r'; break;
			case 'b': c = '\b'; break;
			case 'f': c = '\f'; break;
			case 'u':
				if (!j_hex4 (p, &c)) {
					goto bad;
				}
				p += 4;
				break;
			case 0:
				goto bad;
			default:
				break;
			}
		} else if (c >= 0xC0) {
			/* UTF-8 sequence */
			int	more = c >= 0xF0 ? 3 : c >= 0xE0 ? 2 : 1;
			c &= (0xFFU >> (more + 2));
			while (more-- > 0) {
				if (((unsigned char)*p & 0xC0) != 0x80) {
					goto bad;
				}
				c = (c << 6) | ((unsigned char)*p++ & 0x3F);
			}
		}
		if (c > 0xFF) {
			goto bad;
		}
		sb_putc (&b, (int)c);
	}
	if (*p != '"') {
		goto bad;
	}
	*pp = p + 1;
	*len = b.n;
	return b.s;
bad:
	sb_free (&b);
	return NULL;
}

static struct jv *
j_value (const char **pp, const int depth)
{
	struct jv	*v;
	const char	*p;

	if (depth > 32) {
		return NULL;
	}
	j_skip (pp);
	p = *pp;
	v = xmalloc (sizeof (struct jv));
	if (*p == '"') {
		v->t = J_STR;
		v->s = j_string (pp, &v->len);
		if (!v->s) {
			goto bad;
		}
		return v;
	}
	if (*p == '{' || *p == '[') {
		const int	obj = *p == '{';
		const char	close = obj ? '}' : ']';

		v->t = obj ? J_OBJ : J_ARR;
		(*pp)++;
		j_skip (pp);
		if (**pp == close) {
			(*pp)++;
			return v;
		}
		for (;;) {
			char		*key = NULL;
			struct jv	*item;
			size_t		klen;

			j_skip (pp);
			if (obj) {
				key = j_string (pp, &klen);
				if (!key) {
					goto bad;
				}
				j_skip (pp);
				if (**pp != ':') {
					free (key);
					goto bad;
				}
				(*pp)++;
			}
			item = j_value (pp, depth + 1);
			if (!item) {
				free (key);
				goto bad;
			}
			v->items = xrealloc (v->items,
				sizeof (struct jv *) * (size_t)(v->n + 1));
			if (obj) {
				v->keys = xrealloc (v->keys,
					sizeof (char *) * (size_t)(v->n + 1));
				v->keys[v->n] = key;
			}
			v->items[v->n++] = item;
			j_skip (pp);
			if (**pp == ',') {
				(*pp)++;
				continue;
			}
			if (**pp == close) {
				(*pp)++;
				return v;
			}
			goto bad;
		}
	}
	if (!strncmp (p, "true", 4)) {
		v->t = J_BOOL;
		v->b = 1;
		*pp = p + 4;
		return v;
	}
	if (!strncmp (p, "false", 5)) {
		v->t = J_BOOL;
		*pp = p + 5;
		return v;
	}
	if (!strncmp (p, "null", 4)) {
		v->t = J_NULL;
		*pp = p + 4;
		return v;
	}
	if (*p == '-' || *p == '+' || isdigit ((unsigned char)*p)) {
		const char	*q = p + 1;
		while (isdigit ((unsigned char)*q) || *q == '.' || *q == 'e'
		    || *q == 'E' || *q == '+' || *q == '-') {
			q++;
		}
		v->t = J_NUM;
		v->len = (size_t)(q - p);
		v->s = xmalloc (v->len + 1);
		memcpy (v->s, p, v->len);
		*pp = q;
		return v;
	}
bad:
	jv_free (v);
	return NULL;
}

static struct jv *
j_parse (const char *text)
{
	const char	*p = text;
	struct jv	*v = j_value (&p, 0);

	if (v) {
		j_skip (&p);
		if (*p) {
			jv_free (v);
			return NULL;
		}
	}
	return v;
}

static struct jv *
j_get (const struct jv *obj, const char *key)
{
	int	i;

	if (!obj || obj->t != J_OBJ) {
		return NULL;
	}
	for (i = 0; i < obj->n; i++) {
		if (!strcmp (obj->keys[i], key)) {
			return obj->items[i];
		}
	}
	return NULL;
}

static const char *
j_str (const struct jv *obj, const char *key)
{
	const struct jv *v = j_get (obj, key);
	return v && v->t == J_STR ? v->s : NULL;
}

static int
j_bool (const struct jv *obj, const char *key)
{
	const struct jv *v = j_get (obj, key);
	return v && v->t == J_BOOL && v->b;
}

/* ---------------------------------------------------------------- */
/* programs, activations, addresses                                  */
/* ---------------------------------------------------------------- */

static struct prog_rt *
rt_of (const cob_cobul_prog *p)
{
	return (struct prog_rt *)p->rt;
}

static struct act *
top_act (void)
{
	return nacts ? &acts[nacts - 1] : NULL;
}

/* the activation a hook belongs to: normally the innermost */
static struct act *
find_act (const cob_cobul_prog *p)
{
	int	i;

	for (i = nacts - 1; i >= 0; i--) {
		if (acts[i].p == p) {
			return &acts[i];
		}
	}
	return NULL;
}

static unsigned char *
base_addr (const cob_cobul_prog *p, const int b)
{
	const cob_cobul_base	*base = &p->bases[b];
	unsigned char		*a;

	if (base->ptr) {
		/* a parameter or local item only exists while the
		   program is running */
		if ((base->flags & COB_COBUL_BASE_VOLATILE)
		 && rt_of (p)->active == 0) {
			return NULL;
		}
		a = *base->ptr;
	} else {
		a = base->addr;
	}
	return a ? a + base->off : NULL;
}

/* Address of one occurrence of a field.  subs holds one subscript,
   counted from 1, per OCCURS level, outermost first. */
static unsigned char *
field_addr (const cob_cobul_prog *p, const int idx, const int *subs)
{
	const struct prog_rt	*rt = rt_of (p);
	const cob_cobul_field	*f = &p->fields[idx];
	unsigned char		*a = base_addr (p, f->base);
	int			i;

	if (!a) {
		return NULL;
	}
	a += f->offset;
	for (i = 0; i < rt->ndims[idx]; i++) {
		a += (size_t)(subs[i] - 1)
		   * (size_t)p->fields[rt->dims[idx][i]].size;
	}
	return a;
}

static void
field_cob (const cob_cobul_prog *p, const int idx, unsigned char *addr,
	   cob_field *out)
{
	out->size = (size_t)p->fields[idx].size;
	out->data = addr;
	out->attr = p->fields[idx].attr;
}

static int
attr_is_numeric (const cob_field_attr *a)
{
	return (a->type & 0xF0) == COB_TYPE_NUMERIC
	    && a->type != COB_TYPE_UNKNOWN;
}

/* ---------------------------------------------------------------- */
/* values (SPEC.md 6.2)                                              */
/* ---------------------------------------------------------------- */

/* Appends the value of a field: a number as a string with the
   declared decimal places, null when the bytes are not a valid
   number, otherwise the bytes as a string.  Returns 0 for "not a
   valid number". */
static int
fmt_value (struct sb *b, cob_field *f)
{
	const cob_field_attr	*a = f->attr;

	if (!f->data) {
		sb_put (b, "null");
		return 1;
	}
	if (!attr_is_numeric (a)) {
		sb_json_bytes (b, f->data, f->size);
		return 1;
	}
	if (a->type == COB_TYPE_NUMERIC_FLOAT) {
		float	v;
		memcpy (&v, f->data, sizeof (v));
		if (v != v || v - v != 0) {
			sb_put (b, "null");
			return 0;
		}
		sb_printf (b, "\"%.9g\"", (double)v);
		return 1;
	}
	if (a->type == COB_TYPE_NUMERIC_DOUBLE) {
		double	v;
		memcpy (&v, f->data, sizeof (v));
		if (v != v || v - v != 0) {
			sb_put (b, "null");
			return 0;
		}
		sb_printf (b, "\"%.17g\"", v);
		return 1;
	}
	if ((a->type == COB_TYPE_NUMERIC_DISPLAY
	  || a->type == COB_TYPE_NUMERIC_PACKED)
	 && !cob_is_numeric (f)) {
		sb_put (b, "null");
		return 0;
	}
	{
		cob_decimal	d;
		char		*digits;
		size_t		n;
		int		neg = 0;
		int		scale;

		cob_decimal_init (&d);
		cob_decimal_set_field (&d, f);
		scale = d.scale;
		if (mpz_sgn (d.value) < 0) {
			neg = 1;
			mpz_neg (d.value, d.value);
		}
		digits = mpz_get_str (NULL, 10, d.value);
		n = strlen (digits);
		sb_putc (b, '"');
		if (neg) {
			sb_putc (b, '-');
		}
		if (scale <= 0) {
			sb_put (b, digits);
			if (n != 1 || digits[0] != '0') {
				for (; scale < 0; scale++) {
					sb_putc (b, '0');
				}
			}
		} else if ((size_t)scale >= n) {
			size_t	i;
			sb_put (b, "0.");
			for (i = n; i < (size_t)scale; i++) {
				sb_putc (b, '0');
			}
			sb_put (b, digits);
		} else {
			size_t	i;
			for (i = 0; i < n - (size_t)scale; i++) {
				sb_putc (b, digits[i]);
			}
			sb_putc (b, '.');
			sb_put (b, digits + n - (size_t)scale);
		}
		sb_putc (b, '"');
		free (digits);
		mpz_clear (d.value);
	}
	return 1;
}

/* Is an argument's value too long to be reported ("args" of "stops")?
   Never for the trace file, which has everything. */
static int
arg_left_out (const cob_field *f)
{
	return g.args_max && f && f->size > g.args_max && !g.trace;
}

/* "value":...[,"valid":false][,"hex":"..."] */
static void
fmt_value_member (struct sb *b, cob_field *f, const int raw)
{
	sb_put (b, "\"value\":");
	if (!fmt_value (b, f)) {
		sb_put (b, ",\"valid\":false");
	}
	if (raw && f->data) {
		sb_put (b, ",\"hex\":");
		sb_hex (b, f->data, f->size);
	}
}

/* Is text a decimal number: optional sign, digits, optional point?
   Fills the digits (without the point), their count and the scale. */
static int
parse_number (const char *s, const size_t len, char *digits, int *ndigits,
	      int *scale, int *neg)
{
	size_t	i = 0;
	int	n = 0;
	int	sc = -1;

	*neg = 0;
	while (i < len && s[i] == ' ') {
		i++;
	}
	if (i < len && (s[i] == '-' || s[i] == '+')) {
		*neg = s[i] == '-';
		i++;
	}
	for (; i < len; i++) {
		if (s[i] == '.' && sc < 0) {
			sc = 0;
		} else if (isdigit ((unsigned char)s[i])) {
			if (n == 0 && s[i] == '0' && sc < 0) {
				continue;	/* leading zero */
			}
			if (n >= COB_MAX_DIGITS) {
				return 0;
			}
			digits[n++] = s[i];
			if (sc >= 0) {
				sc++;
			}
		} else {
			break;
		}
	}
	while (i < len && s[i] == ' ') {
		i++;
	}
	if (i != len) {
		return 0;
	}
	if (sc < 0) {
		sc = 0;
	}
	if (n == 0) {
		/* all zeros, or nothing at all */
		size_t	k;
		int	seen = 0;
		for (k = 0; k < len; k++) {
			if (s[k] == '0') {
				seen = 1;
			}
		}
		if (!seen) {
			return 0;
		}
		digits[n++] = '0';
		sc = 0;
	}
	while (n < sc) {
		/* 0.05: digits "5", scale 2 -> "05" */
		memmove (digits + 1, digits, (size_t)n);
		digits[0] = '0';
		n++;
	}
	digits[n] = 0;
	*ndigits = n;
	*scale = sc;
	return 1;
}

/* MOVE of a numeric literal to dst */
static void
move_number (cob_field *dst, const char *digits, const int ndigits,
	     const int scale, const int neg)
{
	unsigned char	buf[COB_MAX_DIGITS + 4];
	cob_field_attr	attr;
	cob_field	src;

	buf[0] = neg ? '-' : '+';
	memcpy (buf + 1, digits, (size_t)ndigits);
	attr.type = COB_TYPE_NUMERIC_DISPLAY;
	attr.digits = (unsigned short)ndigits;
	attr.scale = (short)scale;
	attr.flags = COB_FLAG_HAVE_SIGN | COB_FLAG_SIGN_SEPARATE
		   | COB_FLAG_SIGN_LEADING;
	attr.pic = NULL;
	src.size = (size_t)ndigits + 1;
	src.data = buf;
	src.attr = &attr;
	cob_move (&src, dst);
}

/* MOVE of an alphanumeric literal (or ALL literal) to dst */
static void
move_alnum (cob_field *dst, const unsigned char *s, const size_t len,
	    const int all)
{
	cob_field_attr	attr;
	cob_field	src;
	unsigned char	space = ' ';

	attr.type = all ? COB_TYPE_ALPHANUMERIC_ALL : COB_TYPE_ALPHANUMERIC;
	attr.digits = 0;
	attr.scale = 0;
	attr.flags = 0;
	attr.pic = NULL;
	src.size = len;
	src.data = (unsigned char *)s;
	src.attr = &attr;
	if (len == 0) {
		src.size = 1;
		src.data = &space;
	}
	cob_move (&src, dst);
}

/* SPEC.md 6.4: set by value behaves like a MOVE.  A numeric item takes a
   number, moved as a numeric literal; everything else takes text, moved
   as an alphanumeric literal.  Returns NULL or an error message. */
static const char *
set_by_value (cob_field *dst, const char *text, const size_t len)
{
	if (attr_is_numeric (dst->attr)) {
		char	digits[COB_MAX_DIGITS + 2];
		int	ndigits, scale, neg;

		if (!parse_number (text, len, digits, &ndigits, &scale, &neg)) {
			return "not a number (a numeric field takes a decimal "
			       "number of at most 38 digits; use hex for other bytes)";
		}
		move_number (dst, digits, ndigits, scale, neg);
		return NULL;
	}
	move_alnum (dst, (const unsigned char *)text, len, 0);
	return NULL;
}

/* SET condition-name TO TRUE */
static const char *
set_condition (const cob_cobul_cond *c, cob_field *dst)
{
	static const unsigned char	sp = ' ', zero = '0', hi = 0xFF,
					lo = 0, quote = '"';
	switch (c->kind) {
	case COB_COBUL_VAL_ALNUM:
		move_alnum (dst, (const unsigned char *)c->value,
			    (size_t)c->size, 0);
		return NULL;
	case COB_COBUL_VAL_ALL:
		move_alnum (dst, (const unsigned char *)c->value,
			    (size_t)c->size, 1);
		return NULL;
	case COB_COBUL_VAL_NUMERIC:
		move_number (dst, c->value + 1, c->size, c->scale,
			     c->value[0] == '-');
		return NULL;
	case COB_COBUL_VAL_SPACE:
		move_alnum (dst, &sp, 1, 1);
		return NULL;
	case COB_COBUL_VAL_ZERO:
		if (attr_is_numeric (dst->attr)) {
			move_number (dst, "0", 1, 0, 0);
		} else {
			move_alnum (dst, &zero, 1, 1);
		}
		return NULL;
	case COB_COBUL_VAL_HIGH:
		move_alnum (dst, &hi, 1, 1);
		return NULL;
	case COB_COBUL_VAL_LOW:
		move_alnum (dst, &lo, 1, 1);
		return NULL;
	case COB_COBUL_VAL_QUOTE:
		move_alnum (dst, &quote, 1, 1);
		return NULL;
	default:
		return "this condition name's value cannot be moved";
	}
}

/* ---------------------------------------------------------------- */
/* field references: NAME, NAME(2,1), NAME OF GROUP, GROUP.NAME, #12 */
/* ---------------------------------------------------------------- */

struct fref {
	cob_cobul_prog	*p;
	int		idx;		/* field index, -1 with cond set */
	int		cond;		/* condition index or -1 */
	int		nsubs;
	int		subs[COBUL_MAX_DIMS];
};

/* does field idx carry the names quals[0..n-1] among its parents,
   innermost first? */
static int
has_qualifiers (const cob_cobul_prog *p, int idx, char **quals, const int n)
{
	int	q = 0;

	idx = p->fields[idx].parent;
	while (q < n && idx >= 0) {
		if (name_eq (p->fields[idx].name, quals[q])) {
			q++;
		}
		idx = p->fields[idx].parent;
	}
	return q == n;
}

/* Finds a name in one program.  Returns the number of matches (the
   first is stored); a condition name counts when no data item matches. */
static int
lookup_name (cob_cobul_prog *p, char **parts, const int nparts,
	     struct fref *out)
{
	int	i;
	int	found = 0;

	for (i = 0; i < p->nfields; i++) {
		if (name_eq (p->fields[i].name, parts[0])
		 && has_qualifiers (p, i, parts + 1, nparts - 1)) {
			if (!found) {
				out->p = p;
				out->idx = i;
				out->cond = -1;
			}
			found++;
		}
	}
	if (found) {
		return found;
	}
	for (i = 0; i < p->nconds; i++) {
		const int parent = p->conds[i].field;
		if (name_eq (p->conds[i].name, parts[0])
		 && (nparts == 1
		  || (name_eq (p->fields[parent].name, parts[1])
		   && has_qualifiers (p, parent, parts + 2, nparts - 2))
		  || has_qualifiers (p, parent, parts + 1, nparts - 1))) {
			if (!found) {
				out->p = p;
				out->idx = parent;
				out->cond = i;
			}
			found++;
		}
	}
	return found;
}

/* Resolves a reference.  prog limits the search to one program; without
   it the running programs are searched, innermost first, then the
   others.  Returns NULL or an error message (in a static buffer). */
static const char *
resolve_ref (const char *ref, const char *prog, struct fref *out)
{
	static char	err[256];
	char		*copy = xstrdup (ref);
	char		*parts[16];
	int		nparts = 0;
	char		*s = copy;
	char		*paren;
	int		found = 0;
	int		i;
	struct prog_rt	*rt;

	memset (out, 0, sizeof (*out));
	out->cond = -1;
	err[0] = 0;

	/* subscripts */
	paren = strchr (s, '(');
	if (paren) {
		char	*q = paren + 1;
		*paren = 0;
		while (*q && *q != ')') {
			char	*end;
			long	v;
			while (*q == ' ' || *q == ',') {
				q++;
			}
			if (*q == ')') {
				break;
			}
			v = strtol (q, &end, 10);
			if (end == q || out->nsubs >= COBUL_MAX_DIMS) {
				snprintf (err, sizeof (err),
					  "bad subscript in '%s'", ref);
				goto done;
			}
			out->subs[out->nsubs++] = (int)v;
			q = end;
		}
	}
	/* trim */
	while (*s == ' ') {
		s++;
	}
	for (i = (int)strlen (s) - 1; i >= 0 && s[i] == ' '; i--) {
		s[i] = 0;
	}

	if (*s == '#') {
		/* by id */
		const int	id = atoi (s + 1);
		for (rt = progs; rt; rt = rt->next) {
			if (prog && !name_eq (rt->p->prog_id, prog)) {
				continue;
			}
			if (!prog && nacts && top_act ()->p != rt->p) {
				continue;
			}
			if (id >= 0 && id < rt->p->nfields) {
				out->p = rt->p;
				out->idx = id;
				found = 1;
			}
			break;
		}
		if (!found) {
			snprintf (err, sizeof (err), "no field with id %d", id);
			goto done;
		}
	} else {
		/* A OF B OF C, or C.B.A */
		if (strchr (s, '.')) {
			char	*tok[16];
			int	n = 0;
			char	*t = s;
			while (t && n < 16) {
				char *dot = strchr (t, '.');
				if (dot) {
					*dot = 0;
				}
				tok[n++] = t;
				t = dot ? dot + 1 : NULL;
			}
			for (i = 0; i < n; i++) {
				parts[nparts++] = tok[n - 1 - i];
			}
		} else {
			char	*t = s;
			while (t && nparts < 16) {
				char	*sep = NULL;
				char	*q;
				for (q = t; *q; q++) {
					if (*q == ' '
					 && (!strncasecmp (q, " OF ", 4)
					  || !strncasecmp (q, " IN ", 4))) {
						sep = q;
						break;
					}
				}
				if (sep) {
					*sep = 0;
				}
				while (*t == ' ') {
					t++;
				}
				parts[nparts++] = t;
				t = sep ? sep + 4 : NULL;
			}
		}
		for (i = 0; i < nparts; i++) {
			char	*e = parts[i] + strlen (parts[i]);
			while (e > parts[i] && e[-1] == ' ') {
				*--e = 0;
			}
		}
		if (nparts == 0 || !parts[0][0]) {
			snprintf (err, sizeof (err), "no field named");
			goto done;
		}
		if (prog) {
			for (rt = progs; rt; rt = rt->next) {
				if (name_eq (rt->p->prog_id, prog)) {
					found = lookup_name (rt->p, parts, nparts, out);
					break;
				}
			}
			if (!rt) {
				snprintf (err, sizeof (err),
					  "no program '%s' is loaded", prog);
				goto done;
			}
		} else {
			for (i = nacts - 1; i >= 0 && !found; i--) {
				found = lookup_name (acts[i].p, parts, nparts, out);
			}
			for (rt = progs; rt && !found; rt = rt->next) {
				if (!rt->active) {
					found = lookup_name (rt->p, parts, nparts, out);
				}
			}
		}
		if (!found) {
			snprintf (err, sizeof (err), "no field '%s'", ref);
			goto done;
		}
		if (found > 1) {
			snprintf (err, sizeof (err),
				  "'%s' names %d fields; qualify it "
				  "(NAME OF GROUP) or use its id", ref, found);
			goto done;
		}
	}
	/* subscripts must match the OCCURS levels, or be absent */
	{
		const struct prog_rt	*r = rt_of (out->p);
		const int		nd = r->ndims[out->idx];

		if (out->nsubs && out->nsubs != nd) {
			snprintf (err, sizeof (err),
				  "'%s' needs %d subscript(s)", ref, nd);
			goto done;
		}
		for (i = 0; i < out->nsubs; i++) {
			const int max = out->p->fields[r->dims[out->idx][i]].occurs;
			if (out->subs[i] < 1 || out->subs[i] > max) {
				snprintf (err, sizeof (err),
					  "subscript %d of '%s' is outside 1 to %d",
					  out->subs[i], ref, max);
				goto done;
			}
		}
	}
done:
	free (copy);
	return err[0] ? err : NULL;
}

/* NAME or NAME(1,2) */
static void
sb_field_name (struct sb *b, const cob_cobul_prog *p, const int idx,
	       const int *subs, const int nsubs)
{
	struct sb	n = { NULL, 0, 0 };
	int		i;

	sb_put (&n, p->fields[idx].name);
	if (nsubs) {
		sb_putc (&n, '(');
		for (i = 0; i < nsubs; i++) {
			sb_printf (&n, i ? ",%d" : "%d", subs[i]);
		}
		sb_putc (&n, ')');
	}
	sb_json_str (b, n.s);
	sb_free (&n);
}

/* one entry of a "fields" list */
static void
sb_field_entry (struct sb *b, const cob_cobul_prog *p, const int idx,
		const int *subs, const int nsubs, const int raw, int *count)
{
	cob_field	f;

	if ((*count)++) {
		sb_putc (b, ',');
	}
	sb_put (b, "{\"name\":");
	sb_field_name (b, p, idx, subs, nsubs);
	sb_printf (b, ",\"id\":%d,", idx);
	field_cob (p, idx, field_addr (p, idx, subs), &f);
	if (!f.data) {
		sb_put (b, "\"value\":null,\"available\":false}");
		return;
	}
	fmt_value_member (b, &f, raw);
	sb_putc (b, '}');
}

/* how many occurrences of an OCCURS item exist now */
static int
occurs_now (const cob_cobul_prog *p, const int idx, const int *subs)
{
	const cob_cobul_field	*f = &p->fields[idx];
	int			n = f->occurs;

	if (f->depending >= 0 && rt_of (p)->ndims[f->depending] == 0) {
		cob_field	d;
		field_cob (p, f->depending,
			   field_addr (p, f->depending, subs), &d);
		if (d.data && attr_is_numeric (d.attr)
		 && ((d.attr->type != COB_TYPE_NUMERIC_DISPLAY
		   && d.attr->type != COB_TYPE_NUMERIC_PACKED)
		  || cob_is_numeric (&d))) {
			const int v = cob_get_int (&d);
			if (v >= 0 && v < n) {
				n = v;
			}
		}
	}
	return n;
}

/* every occurrence of a field */
static void
each_occurrence (struct sb *b, const cob_cobul_prog *p, const int idx,
		 const int level, int *subs, const int raw, int *count)
{
	const struct prog_rt	*rt = rt_of (p);
	int			i, n;

	if (level == rt->ndims[idx]) {
		sb_field_entry (b, p, idx, subs, level, raw, count);
		return;
	}
	n = occurs_now (p, rt->dims[idx][level], subs);
	for (i = 1; i <= n; i++) {
		subs[level] = i;
		each_occurrence (b, p, idx, level + 1, subs, raw, count);
	}
}

/* ---------------------------------------------------------------- */
/* changes                                                           */
/* ---------------------------------------------------------------- */

static void
snap_take (const cob_cobul_prog *p, const int set, const int b)
{
	struct snap	*s = &rt_of (p)->snap[set][b];
	unsigned char	*a = base_addr (p, b);

	if (!a) {
		s->addr = NULL;
		return;
	}
	if (!s->copy) {
		s->size = p->bases[b].size;
		s->copy = xmalloc ((size_t)s->size);
	}
	s->addr = a;
	memcpy (s->copy, a, (size_t)s->size);
}

static void
snap_alloc (const cob_cobul_prog *p, const int set)
{
	struct prog_rt	*rt = rt_of (p);

	if (!rt->snap[set]) {
		rt->snap[set] = xmalloc (sizeof (struct snap)
					 * (size_t)(p->nbases + 1));
	}
}

/* remember the current state of a program as "unchanged" */
static void
snap_baseline (const cob_cobul_prog *p, const int set)
{
	int	b;

	snap_alloc (p, set);
	for (b = 0; b < p->nbases; b++) {
		const struct snap *s = &rt_of (p)->snap[set][b];
		if (!s->copy || s->addr != base_addr (p, b)) {
			snap_take (p, set, b);
		}
	}
}

static void
changed_occurrences (struct sb *out, const cob_cobul_prog *p, const int idx,
		     const int level, int *subs, const int off,
		     const struct snap *s, const unsigned char *cur,
		     const int lo, const int hi, const int raw, int *count)
{
	const struct prog_rt	*rt = rt_of (p);
	const cob_cobul_field	*f = &p->fields[idx];

	if (level == rt->ndims[idx]) {
		if (off + f->size > s->size) {
			return;
		}
		if (lo < 0
		 || memcmp (s->copy + off, cur + off, (size_t)f->size)) {
			sb_field_entry (out, p, idx, subs, level, raw, count);
		}
		return;
	}
	{
		const cob_cobul_field	*d = &p->fields[rt->dims[idx][level]];
		int			i;

		for (i = 0; i < d->occurs; i++) {
			const int o = off + i * d->size;
			if (lo >= 0) {
				if (o + d->size <= lo) {
					continue;
				}
				if (o >= hi) {
					break;
				}
			}
			subs[level] = i + 1;
			changed_occurrences (out, p, idx, level + 1, subs, o,
					     s, cur, lo, hi, raw, count);
		}
	}
}

/* Appends the fields of all programs whose bytes differ from the
   snapshot, then makes the present state the snapshot. */
static void
changes_collect (struct sb *out, const int set, const int raw,
		 const int groups, int *count)
{
	struct prog_rt	*rt;

	for (rt = progs; rt; rt = rt->next) {
		const cob_cobul_prog	*p = rt->p;
		int			b, i;

		snap_alloc (p, set);
		for (b = 0; b < p->nbases; b++) {
			struct snap	*s = &rt->snap[set][b];
			unsigned char	*cur = base_addr (p, b);
			int		lo = -1, hi = -1;

			if (!cur) {
				s->addr = NULL;
				continue;
			}
			if (s->copy && s->addr == cur) {
				/* first and last byte that differ */
				for (lo = 0; lo < s->size; lo++) {
					if (s->copy[lo] != cur[lo]) {
						break;
					}
				}
				if (lo == s->size) {
					continue;
				}
				for (hi = s->size; hi > lo; hi--) {
					if (s->copy[hi - 1] != cur[hi - 1]) {
						break;
					}
				}
			} else if (!s->copy) {
				s->size = p->bases[b].size;
				s->copy = xmalloc ((size_t)s->size);
			}
			/* lo < 0: storage not seen before, all of it is new */
			for (i = 0; i < p->nfields; i++) {
				const cob_cobul_field	*f = &p->fields[i];
				int			subs[COBUL_MAX_DIMS];

				if (f->base != b) {
					continue;
				}
				if ((f->flags & COB_COBUL_FLD_GROUP) && !groups) {
					continue;
				}
				changed_occurrences (out, p, i, 0, subs,
						     f->offset, s, cur, lo, hi,
						     raw, count);
			}
			s->addr = cur;
			memcpy (s->copy, cur, (size_t)s->size);
		}
	}
}

/* ---------------------------------------------------------------- */
/* controller connection                                             */
/* ---------------------------------------------------------------- */

#ifdef	COBUL_HAVE_SOCKET

static void
ctl_lost (const char *why)
{
	if (g.fd >= 0) {
		close (g.fd);
		g.fd = -1;
	}
	if (!g.is_copy) {
		fprintf (stderr, "cobul: %s\n", why);
	}
	cobul_end_run (COBUL_EXIT_CTL, "killed");
}

static void
ctl_send (const char *line, const size_t len)
{
	size_t	off = 0;

	while (off < len) {
		const ssize_t n = send (g.fd, line + off, len - off, 0);
		if (n < 0) {
			if (errno == EINTR) {
				continue;
			}
			ctl_lost ("connection to the controller closed");
		}
		off += (size_t)n;
	}
}

static void
ctl_send_sb (struct sb *b)
{
	sb_putc (b, '\n');
	ctl_send (b->s, b->n);
}

/* one line from the controller, without its newline */
static char *
ctl_readline (void)
{
	static char	*line = NULL;
	char		*nl;

	for (;;) {
		nl = g.rlen ? memchr (g.rbuf, '\n', g.rlen) : NULL;
		if (nl) {
			const size_t n = (size_t)(nl - g.rbuf);
			line = xrealloc (line, n + 1);
			memcpy (line, g.rbuf, n);
			line[n] = 0;
			g.rlen -= n + 1;
			memmove (g.rbuf, nl + 1, g.rlen);
			return line;
		}
		if (g.rlen + 4096 > g.rcap) {
			g.rcap = g.rcap * 2 + 8192;
			g.rbuf = xrealloc (g.rbuf, g.rcap);
		}
		{
			const ssize_t n = recv (g.fd, g.rbuf + g.rlen,
						g.rcap - g.rlen, 0);
			if (n < 0 && errno == EINTR) {
				continue;
			}
			if (n <= 0) {
				ctl_lost ("connection to the controller closed");
			}
			g.rlen += (size_t)n;
		}
	}
}

static void
ctl_connect (const char *path)
{
	struct sockaddr_un	addr;

	if (strlen (path) >= sizeof (addr.sun_path)) {
		fprintf (stderr, "cobul: COBUL_CTL path is too long\n");
		exit (COBUL_EXIT_CTL);
	}
	if (!g.ctl_path) {
		g.ctl_path = xstrdup (path);
	}
	g.fd = socket (AF_UNIX, SOCK_STREAM, 0);
	memset (&addr, 0, sizeof (addr));
	addr.sun_family = AF_UNIX;
	strcpy (addr.sun_path, path);
	if (g.fd < 0
	 || connect (g.fd, (struct sockaddr *)&addr, sizeof (addr)) < 0) {
		if (g.is_copy) {
			_exit (COBUL_EXIT_CTL);
		}
		fprintf (stderr, "cobul: cannot connect to controller at %s: %s\n",
			 path, strerror (errno));
		exit (COBUL_EXIT_CTL);
	}
	(void)fcntl (g.fd, F_SETFD, FD_CLOEXEC);
#ifdef	SO_NOSIGPIPE
	{
		int one = 1;
		(void)setsockopt (g.fd, SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof (one));
	}
#endif
}

#else	/* !COBUL_HAVE_SOCKET */

static void ctl_send_sb (struct sb *b) { (void)b; }
static char *ctl_readline (void) { return NULL; }
static void ctl_connect (const char *path) { (void)path; }

#endif

static void
reply_ok (struct sb *b, const struct jv *cmd)
{
	const struct jv *id = j_get (cmd, "id");

	b->n = 0;
	sb_put (b, "{\"id\":");
	if (id && id->t == J_NUM) {
		sb_put (b, id->s);
	} else if (id && id->t == J_STR) {
		sb_json_str (b, id->s);
	} else {
		sb_put (b, "null");
	}
	sb_put (b, ",\"ok\":true");
}

static void
reply_err (struct sb *b, const struct jv *cmd, const char *msg)
{
	reply_ok (b, cmd);
	b->n -= 4;	/* true */
	b->s[b->n] = 0;
	sb_put (b, "false,\"error\":");
	sb_json_str (b, msg);
}

/* the open PERFORMs, innermost first */
static void
sb_open_performs (struct sb *b, const struct act *a)
{
	int	i;

	sb_putc (b, '[');
	for (i = a->depth; i >= 1; i--) {
		const struct pframe	*f = &a->frames[i];
		const char		*name;

		if (i != a->depth) {
			sb_putc (b, ',');
		}
		name = f->from_para >= 0 ? a->p->paras[f->from_para].name : NULL;
		sb_put (b, "{\"ends_at\":");
		sb_json_str (b, f->ends_at);
		sb_put (b, ",\"returns_to\":{\"para\":");
		sb_json_str (b, name);
		sb_printf (b, ",\"line\":%u}}", COB_GET_LINE_NUM (f->stmt));
	}
	sb_putc (b, ']');
}

/* a list of event type names as a mask; -1 for a bad list */
static long
event_mask (const struct jv *ev)
{
	unsigned int	mask = 0;
	int		i;

	if (ev->t != J_ARR) {
		return -1;
	}
	for (i = 0; i < ev->n; i++) {
		const char *s = ev->items[i]->t == J_STR ? ev->items[i]->s : "";
		if (!strcmp (s, "prog_enter")) {
			mask |= EV_PROG_ENTER;
		} else if (!strcmp (s, "boundary")) {
			mask |= EV_BOUNDARY;
		} else if (!strcmp (s, "prog_exit")) {
			mask |= EV_PROG_EXIT;
		} else if (!strcmp (s, "external")) {
			mask |= EV_EXTERNAL;
		} else if (!strcmp (s, "external_pending")) {
			mask |= EV_PENDING;
		} else if (!strcmp (s, "decision")) {
			mask |= EV_DECISION;
		} else if (!strcmp (s, "anchor")) {
			mask |= EV_ANCHOR;
		} else if (!strcmp (s, "unit")) {
			mask |= EV_UNIT;
		} else {
			return -1;
		}
	}
	return (long)mask;
}

static void
context_free (void)
{
	int	i;

	for (i = 0; i < context.n; i++) {
		free (context.parts[i].was);
	}
	free (context.parts);
	free (context.prog);
	context.parts = NULL;
	context.prog = NULL;
	context.n = 0;
}

/* {"prog": PROGRAM, "parts": [[item, offset in it, bytes], ...]}, the
   items by their number in the field table; {} or null: no more */
static const char *
context_set (const struct jv *cx)
{
	const struct jv	*parts;
	int		i, j;

	context_free ();
	if (cx->t == J_NULL || (cx->t == J_OBJ && !cx->n)) {
		return NULL;
	}
	parts = cx->t == J_OBJ ? j_get (cx, "parts") : NULL;
	if (!parts || parts->t != J_ARR || !j_str (cx, "prog")) {
		return "context must have a prog and parts: "
		       "[[item, offset, bytes], ...]";
	}
	for (i = 0; i < parts->n; i++) {
		const struct jv	*x = parts->items[i];

		if (x->t != J_ARR || x->n != 3) {
			return "context: a part is [item, offset, bytes]";
		}
		for (j = 0; j < 3; j++) {
			if (x->items[j]->t != J_NUM
			 || atol (x->items[j]->s) < (j == 2 ? 1 : 0)) {
				return "context: a part is "
				       "[item, offset, bytes]";
			}
		}
	}
	context.parts = xmalloc (sizeof (struct ctx_part)
				 * ((size_t)parts->n + 1));
	for (i = 0; i < parts->n; i++) {
		struct ctx_part	*c = &context.parts[i];

		c->field = atoi (parts->items[i]->items[0]->s);
		c->off = atoi (parts->items[i]->items[1]->s);
		c->size = atoi (parts->items[i]->items[2]->s);
		c->known = 0;
		c->was = xmalloc ((size_t)c->size);
	}
	context.n = parts->n;
	context.prog = xstrdup (j_str (cx, "prog"));
	return NULL;
}

/* ,"ctx":[[part, "hex"], ...]: the parts that are not as they were said
   last (all of them the first time).  A part with no storage now, or
   that is not within its item's record, is not said. */
static void
context_put (struct sb *b, const cob_cobul_prog *p)
{
	int	i, some = 0;

	for (i = 0; i < context.n; i++) {
		struct ctx_part		*c = &context.parts[i];
		const cob_cobul_field	*f;
		const unsigned char	*a;

		if (c->field >= p->nfields) {
			continue;
		}
		f = &p->fields[c->field];
		if (f->offset + c->off + c->size > p->bases[f->base].size) {
			continue;
		}
		a = base_addr (p, f->base);
		if (!a) {
			continue;
		}
		a += f->offset + c->off;
		if (c->known && !memcmp (a, c->was, (size_t)c->size)) {
			continue;
		}
		memcpy (c->was, a, (size_t)c->size);
		c->known = 1;
		sb_printf (b, "%s[%d,", some++ ? "," : ",\"ctx\":[", i);
		sb_hex (b, c->was, (size_t)c->size);
		sb_putc (b, ']');
	}
	if (some) {
		sb_putc (b, ']');
	}
}

static const char *
cmd_stops (const struct jv *cmd)
{
	const struct jv	*ev = j_get (cmd, "events");
	const struct jv	*co = j_get (cmd, "collect");
	const struct jv	*pa = j_get (cmd, "paras");
	const struct jv	*op = j_get (cmd, "open_performs");
	const struct jv	*qu = j_get (cmd, "quiet");
	int		i;

	if (ev) {
		const long mask = event_mask (ev);
		if (mask < 0) {
			return "events must be a list of event types";
		}
		g.stop_mask = (unsigned int)mask;
	}
	if (co) {
		const long mask = event_mask (co);
		if (mask < 0 || (mask & EV_PENDING)) {
			return "collect must be a list of event types "
			       "(not external_pending, which is only a stop)";
		}
		g.collect_mask = (unsigned int)mask;
	}
	if (pa) {
		if (pa->t != J_ARR && pa->t != J_NULL) {
			return "paras must be a list";
		}
		for (i = 0; i < g.nstop_paras; i++) {
			free (g.stop_paras[i]);
		}
		free (g.stop_paras);
		g.stop_paras = NULL;
		g.nstop_paras = 0;
		if (pa->t == J_ARR && pa->n) {
			g.stop_paras = xmalloc (sizeof (char *) * (size_t)pa->n);
			for (i = 0; i < pa->n; i++) {
				if (pa->items[i]->t == J_STR) {
					g.stop_paras[g.nstop_paras++] =
						xstrdup (pa->items[i]->s);
				}
			}
		}
	}
	if (op) {
		g.open_performs = op->t == J_BOOL && op->b;
	}
	if (j_get (cmd, "context")) {
		const char	*err = context_set (j_get (cmd, "context"));

		if (err) {
			return err;
		}
	}
	if (j_get (cmd, "anchors")) {
		const struct jv	*an = j_get (cmd, "anchors");

		if (an->t != J_ARR && an->t != J_NULL) {
			return "anchors must be a list of anchor numbers";
		}
		free (stop_anchors);
		stop_anchors = NULL;
		nstop_anchors = 0;
		if (an->t == J_ARR && an->n) {
			stop_anchors = xmalloc (sizeof (int) * (size_t)an->n);
			for (i = 0; i < an->n; i++) {
				if (an->items[i]->t == J_NUM) {
					stop_anchors[nstop_anchors++] =
						(int)atol (an->items[i]->s);
				}
			}
		}
	}
	if (j_get (cmd, "args")) {
		/* argument values longer than this many bytes are left out
		   of the events (null); 0 or null: all are reported */
		const struct jv *am = j_get (cmd, "args");
		if (am->t != J_NUM && am->t != J_NULL) {
			return "args must be a number of bytes";
		}
		g.args_max = am->t == J_NUM && atol (am->s) > 0
			   ? (size_t)atol (am->s) : 0;
	}
	if (qu) {
		/* {"PROGRAM": [decision ids]}: those decisions are reported
		   without their parts.  Replaces what was asked before. */
		if (qu->t != J_OBJ && qu->t != J_NULL) {
			return "quiet must be an object: program -> decision ids";
		}
		while (g.quiets) {
			struct quiet *q = g.quiets;
			g.quiets = q->next;
			free (q->prog);
			free (q->ids);
			free (q);
		}
		g.quiet_gen++;
		for (i = 0; qu->t == J_OBJ && i < qu->n; i++) {
			const struct jv	*ids = qu->items[i];
			struct quiet	*q;
			int		j;

			if (ids->t != J_ARR) {
				return "quiet: each program has a list of ids";
			}
			q = xmalloc (sizeof (struct quiet));
			q->prog = xstrdup (qu->keys[i]);
			q->n = 0;
			for (j = 0; j < ids->n; j++) {
				if (ids->items[j]->t == J_NUM
				 && atoi (ids->items[j]->s) >= q->n) {
					q->n = atoi (ids->items[j]->s) + 1;
				}
			}
			q->ids = xmalloc ((size_t)q->n + 1);
			memset (q->ids, 0, (size_t)q->n + 1);
			for (j = 0; j < ids->n; j++) {
				if (ids->items[j]->t == J_NUM
				 && atoi (ids->items[j]->s) >= 0) {
					q->ids[atoi (ids->items[j]->s)] = 1;
				}
			}
			q->next = g.quiets;
			g.quiets = q;
		}
	}
	return NULL;
}

static const char *
cmd_get (const struct jv *cmd, struct sb *out)
{
	const char	*prog = j_str (cmd, "prog");
	const int	raw = j_bool (cmd, "raw");
	const int	groups = j_bool (cmd, "groups");
	const struct jv	*list = j_get (cmd, "fields");
	int		count = 0;
	int		i;
	struct sb	b = { NULL, 0, 0 };

	if (!list) {
		list = j_get (cmd, "names");
	}
	if (!list) {
		list = j_get (cmd, "ids");
	}
	sb_putc (&b, '[');
	if (j_bool (cmd, "all") || !list) {
		struct prog_rt	*rt;
		for (rt = progs; rt; rt = rt->next) {
			if (prog ? !name_eq (rt->p->prog_id, prog)
				 : (nacts && top_act ()->p != rt->p)) {
				continue;
			}
			for (i = 0; i < rt->p->nfields; i++) {
				int	subs[COBUL_MAX_DIMS];
				if ((rt->p->fields[i].flags & COB_COBUL_FLD_GROUP)
				 && !groups) {
					continue;
				}
				each_occurrence (&b, rt->p, i, 0, subs, raw, &count);
			}
		}
	} else {
		if (list->t != J_ARR) {
			sb_free (&b);
			return "fields must be a list";
		}
		for (i = 0; i < list->n; i++) {
			const struct jv	*it = list->items[i];
			struct fref	r;
			const char	*err;
			char		idref[32];

			if (it->t == J_NUM) {
				snprintf (idref, sizeof (idref), "#%d", atoi (it->s));
				err = resolve_ref (idref, prog, &r);
			} else if (it->t == J_STR) {
				err = resolve_ref (it->s, prog, &r);
			} else {
				err = "a field is named by a string or an id";
			}
			if (err) {
				sb_free (&b);
				return err;
			}
			if (r.cond >= 0) {
				sb_free (&b);
				return "a condition name has no value of its own; "
				       "read its parent";
			}
			if (r.nsubs || rt_of (r.p)->ndims[r.idx] == 0) {
				sb_field_entry (&b, r.p, r.idx, r.subs, r.nsubs,
						raw, &count);
			} else {
				each_occurrence (&b, r.p, r.idx, 0, r.subs, raw,
						 &count);
			}
		}
	}
	sb_putc (&b, ']');
	sb_put (out, ",\"fields\":");
	sb_put (out, b.s);
	sb_free (&b);
	return NULL;
}

static int
hex_digit (const int c)
{
	if (c >= '0' && c <= '9') {
		return c - '0';
	}
	if (c >= 'a' && c <= 'f') {
		return c - 'a' + 10;
	}
	if (c >= 'A' && c <= 'F') {
		return c - 'A' + 10;
	}
	return -1;
}

/* The bytes that hex digits stand for, or NULL when they are not
   pairs of hex digits. */
static unsigned char *
hex_bytes (const char *hex, size_t *len)
{
	const size_t	n = strlen (hex);
	unsigned char	*buf;
	size_t		k;

	if (n % 2) {
		return NULL;
	}
	buf = xmalloc (n / 2 + 1);
	for (k = 0; k < n / 2; k++) {
		const int hi = hex_digit (hex[k * 2]);
		const int lo = hex_digit (hex[k * 2 + 1]);
		if (hi < 0 || lo < 0) {
			free (buf);
			return NULL;
		}
		buf[k] = (unsigned char)((hi << 4) | lo);
	}
	*len = n / 2;
	return buf;
}

/* Is v a value an external operation can be supplied with: a string or
   a number (stored as a MOVE would), null (leave the item as it is), or
   {"hex": "..."} for the exact bytes?  An object without hex is read by
   its "value". */
static const char *
check_value (const struct jv *v)
{
	if (v->t == J_OBJ) {
		const char *hex = j_str (v, "hex");
		if (hex) {
			size_t		n = 0;
			unsigned char	*bytes = hex_bytes (hex, &n);
			if (!bytes) {
				return "hex must be pairs of hex digits";
			}
			free (bytes);
			return NULL;
		}
		v = j_get (v, "value");
		if (!v) {
			return "a value given as an object needs \"value\" or \"hex\"";
		}
	}
	if (v->t == J_NULL || v->t == J_STR || v->t == J_NUM) {
		return NULL;
	}
	return "a value is a string, a number, null or {\"hex\": \"...\"}";
}

/* Gives a field a supplied value (see check_value). */
static void
supplied_value (cob_field *f, const struct jv *v)
{
	if (!f || !f->data || !v) {
		return;
	}
	if (v->t == J_OBJ) {
		const char *hex = j_str (v, "hex");
		if (hex) {
			size_t		n = 0;
			unsigned char	*bytes = hex_bytes (hex, &n);
			if (bytes) {
				memcpy (f->data, bytes, n < f->size ? n : f->size);
				free (bytes);
			}
			return;
		}
		v = j_get (v, "value");
		if (!v) {
			return;
		}
	}
	if (v->t == J_STR || v->t == J_NUM) {
		if (set_by_value (f, v->s, v->len)) {
			/* not a number for a numeric item: store the text */
			move_alnum (f, (const unsigned char *)v->s, v->len, 0);
		}
	}
}

/* Writes one field: by value, by hex, or (an 88-level name) true.
   With check_only nothing is written: the request is only examined.
   Returns NULL or an error message. */
static const char *
set_field (const struct jv *name, const struct jv *value, const char *hex,
	   const struct jv *subs, const char *prog, const int check_only)
{
	struct fref	r;
	const char	*err;
	cob_field	f;
	char		idref[32];
	int		i;

	if (name && name->t == J_NUM) {
		snprintf (idref, sizeof (idref), "#%d", atoi (name->s));
		err = resolve_ref (idref, prog, &r);
	} else if (name && name->t == J_STR) {
		err = resolve_ref (name->s, prog, &r);
	} else {
		err = "set needs a name or an id";
	}
	if (err) {
		return err;
	}
	if (subs && subs->t == J_ARR && subs->n) {
		if (subs->n != rt_of (r.p)->ndims[r.idx]) {
			return "wrong number of subscripts";
		}
		r.nsubs = subs->n;
		for (i = 0; i < subs->n; i++) {
			const int max =
			    r.p->fields[rt_of (r.p)->dims[r.idx][i]].occurs;
			r.subs[i] = subs->items[i]->t == J_NUM
				  ? atoi (subs->items[i]->s) : 0;
			if (r.subs[i] < 1 || r.subs[i] > max) {
				return "subscript out of range";
			}
		}
	}
	if (rt_of (r.p)->ndims[r.idx] != r.nsubs) {
		return "this item is in a table: give its subscripts, "
		       "as in NAME(2)";
	}
	field_cob (r.p, r.idx, field_addr (r.p, r.idx, r.subs), &f);
	if (!f.data) {
		return "the field has no address (LINKAGE or BASED item "
		       "that is not set)";
	}
	if (r.cond >= 0) {
		if (hex) {
			return "a condition name cannot be set by hex";
		}
		if (!value
		 || !((value->t == J_BOOL && value->b)
		   || (value->t == J_STR && name_eq (value->s, "true")))) {
			return "a condition name can only be set to true: "
			       "no single value makes it false";
		}
		if (r.p->conds[r.cond].kind == COB_COBUL_VAL_OTHER) {
			return "this condition name's value cannot be moved";
		}
		return check_only ? NULL
				  : set_condition (&r.p->conds[r.cond], &f);
	}
	if (hex) {
		const size_t	n = strlen (hex);
		unsigned char	*buf;
		size_t		k;

		if (value) {
			return "give either value or hex, not both";
		}
		if (n != f.size * 2) {
			static char msg[96];
			snprintf (msg, sizeof (msg),
				  "hex gives %lu byte(s) but the field has %lu",
				  (unsigned long)(n / 2), (unsigned long)f.size);
			return msg;
		}
		buf = xmalloc (f.size);
		for (k = 0; k < f.size; k++) {
			const int hi = hex_digit (hex[k * 2]);
			const int lo = hex_digit (hex[k * 2 + 1]);
			if (hi < 0 || lo < 0) {
				free (buf);
				return "hex has a character that is not a hex digit";
			}
			buf[k] = (unsigned char)((hi << 4) | lo);
		}
		if (!check_only) {
			memcpy (f.data, buf, f.size);
		}
		free (buf);
		return NULL;
	}
	if (value && (value->t == J_STR || value->t == J_NUM)) {
		if (check_only) {
			char	digits[COB_MAX_DIGITS + 2];
			int	nd, sc, neg;
			if (attr_is_numeric (f.attr)
			 && !parse_number (value->s, value->len, digits, &nd,
					   &sc, &neg)) {
				return "not a number (a numeric field takes a "
				       "decimal number of at most 38 digits; "
				       "use hex for other bytes)";
			}
			return NULL;
		}
		return set_by_value (&f, value->s, value->len);
	}
	return "set needs a value (a string) or hex";
}


/* the parts of the condition being evaluated (cob_cobul_part) */
static struct sb	dec_parts = { NULL, 0, 0 };
static int		dec_nparts = 0;
/* a probe is running (cmd_probe): its decisions go here, not out */
static int		probing = 0;

/* A trial: a copy of the run that is asked nothing and says nothing but
   one line.  It goes on from a mark with some of what the run is given
   changed, and is over when it has made the decisions the run made and
   comes to the one after them (the gate), or has made another and then
   comes to the gate again, or has made enough of them, or ends.  The
   line says which, and what the decision it stopped at compared. */
static struct {
	int		on;
	int		fd;		/* where its line goes */
	int		n;		/* decisions to make as the run made them */
	int		i;		/* ... made so far */
	int		*want;		/* each: number * 2 + outcome */
	int		gate;		/* the decision after them, -1: none */
	int		later;		/* decisions it may make once it left that way */
	int		left;		/* it has */
	char		*prog;		/* only this program's decisions count */
	struct sb	line;
} trial;

static void	fd_write_all (const int, const char *, size_t);

static void
trial_say (void)
{
	fd_write_all (trial.fd, trial.line.s, trial.line.n);
	_exit (0);
}

/* The trial's run is over before it came to anything that ends it. */
static void
trial_end (void)
{
	if (!trial.left) {
		sb_printf (&trial.line, "{\"reached\":false,\"at\":%d", trial.i);
	}
	sb_put (&trial.line, ",\"ended\":true}\n");
	trial_say ();
}

static void
trial_parts (struct sb *b)
{
	if (dec_nparts) {
		sb_put (b, ",\"parts\":[");
		sb_put (b, dec_parts.s);
		sb_putc (b, ']');
	}
}

static void
trial_decision (const int id, const int outcome)
{
	struct sb	*b = &trial.line;
	const int	o = outcome != 0;

	if (!trial.left) {
		if (trial.i < trial.n && trial.want[trial.i] == id * 2 + o) {
			trial.i++;
			return;
		}
		if (trial.i == trial.n && (trial.gate < 0 || trial.gate == id)) {
			sb_printf (b, "{\"reached\":true,\"at\":%d,\"id\":%d,"
				   "\"outcome\":%s", trial.i, id,
				   o ? "true" : "false");
			trial_parts (b);
			sb_put (b, "}\n");
			trial_say ();
		}
		/* another decision, or another way: where, and what it
		   compared */
		trial.left = 1;
		sb_printf (b, "{\"reached\":false,\"at\":%d,\"id\":%d,"
			   "\"outcome\":%s", trial.i, id, o ? "true" : "false");
		trial_parts (b);
		if (trial.gate < 0 || trial.later <= 0) {
			sb_put (b, "}\n");
			trial_say ();
		}
		return;
	}
	if (id == trial.gate) {
		sb_printf (b, ",\"again\":{\"outcome\":%s", o ? "true" : "false");
		trial_parts (b);
		sb_put (b, "}}\n");
		trial_say ();
	}
	if (--trial.later <= 0) {
		sb_put (b, "}\n");
		trial_say ();
	}
}
static int		probe_brief = 0;	/* outcomes only, no parts */
static struct sb	probe_out = { NULL, 0, 0 };
static int		probe_nout = 0;

static const char	*set_field (const struct jv *, const struct jv *,
				    const char *, const struct jv *,
				    const char *, const int);

/* {"cmd":"probe","n":K,"trials":[[SET, ...], ...]}: probe K of the
   program the copy is stopped in (-fcobul-probes), once for each trial:
   the data items are given the trial's values (SET as for "set": name
   or id, value or hex, subs), the probe runs (the statements of a
   paragraph that lead to a decision, and the decision), and the items
   are put back as they were.  The reply has, for each trial, the
   decisions the probe made, as in a decision event: {"id","outcome",
   "parts"} ("brief": true: without the parts), or the error of a SET or
   of a fault in the probe.  "bases": [n, ...]: only this storage is put
   back (what the probe names: its "probe_saves"), not all of it. */
/* what the process is doing, for the last word of a copy that a signal
   ends (cob_cobul_terminate) */
static const char	*volatile doing = "in the run";

/* a fault in a probe's code (a subscript that is no subscript with the
   values of a trial, a pointer that points nowhere): the trial is said
   to have failed and the copy goes on */
static sigjmp_buf	probe_jmp;
static volatile int	probe_sig = 0;

static void
probe_fault (int sig)
{
	probe_sig = sig;
	siglongjmp (probe_jmp, 1);
}

/* the runtime is about to end the process (a runtime error, a stop):
   in a probe that is the trial's failure, as a fault is, and the process
   stays.  Called by cob_stop_run and cob_hard_failure before anything
   is taken down. */
void
cob_cobul_probe_fail (const int code)
{
	if (probing) {
		probe_sig = code ? code : -1;
		siglongjmp (probe_jmp, 1);
	}
}

static const char *
cmd_probe_ (const struct jv *cmd, struct sb *out)
{
	static const int	sigs[] = { SIGSEGV, SIGBUS, SIGFPE, SIGILL, SIGABRT };
	const struct act	*a = top_act ();
	const struct jv		*n = j_get (cmd, "n");
	const struct jv		*trials = j_get (cmd, "trials");
	const struct jv		*only = j_get (cmd, "bases");
	cob_cobul_prog		*p;
	unsigned char		**save;
	char			*keep;
	cob_global		*glob = cob_get_global_ptr ();
	struct sigaction	old[5], act;
	int			i, t;

	if (!a) {
		return "no program is running";
	}
	p = a->p;
	if (!p->call) {
		return "the program was not compiled with -fcobul-probes";
	}
	if (!n || n->t != J_NUM || atol (n->s) < 0) {
		return "n must be the number of a probe";
	}
	if (!trials || trials->t != J_ARR) {
		return "trials must be a list of lists of values";
	}
	if (only && only->t != J_ARR) {
		return "bases must be a list of numbers";
	}
	/* what is put back after each trial: all the program's storage, or
	   with "bases" (the probe's "probe_saves": what it names) only that */
	keep = cob_malloc ((size_t)(p->nbases + 1));
	for (i = 0; i < p->nbases; i++) {
		keep[i] = only ? 0 : 1;
	}
	for (i = 0; only && i < only->n; i++) {
		const long b = only->items[i]->t == J_NUM
			     ? atol (only->items[i]->s) : -1;
		if (b >= 0 && b < p->nbases) {
			keep[b] = 1;
		}
	}
	memset (&act, 0, sizeof (act));
	act.sa_handler = probe_fault;
	sigemptyset (&act.sa_mask);
	act.sa_flags = SA_NODEFER;
	for (i = 0; i < 5; i++) {
		sigaction (sigs[i], &act, &old[i]);
	}
	doing = "in a probe: keeping what is there";
	save = cob_malloc (sizeof (unsigned char *) * (size_t)(p->nbases + 1));
	for (i = 0; i < p->nbases; i++) {
		unsigned char	*volatile addr = keep[i] ? base_addr (p, i) : NULL;

		save[i] = NULL;
		if (addr && p->bases[i].size > 0) {
			/* (storage that is not all there, a record of LINKAGE
			   longer than what was passed: not kept, not put back) */
			unsigned char	*volatile copy
				= cob_malloc ((size_t)p->bases[i].size);

			probe_sig = 0;
			if (sigsetjmp (probe_jmp, 1) == 0) {
				memcpy (copy, addr, (size_t)p->bases[i].size);
				save[i] = copy;
			} else {
				cob_free (copy);
			}
		}
	}
	probe_brief = j_bool (cmd, "brief");
	sb_put (out, ",\"results\":[");
	for (t = 0; t < trials->n; t++) {
		const struct jv		*sets = trials->items[t];
		const char		*err = NULL;
		const unsigned int	stmt = p->stmt;
		const int		ec = glob ? glob->cob_exception_code : 0;

		if (t) {
			sb_putc (out, ',');
		}
		if (!sets || sets->t != J_ARR) {
			err = "a trial must be a list of values";
		}
		for (i = 0; !err && i < sets->n; i++) {
			const struct jv	*x = sets->items[i];
			const struct jv	*name = j_get (x, "name");

			if (!name) {
				name = j_get (x, "id");
			}
			err = set_field (name, j_get (x, "value"),
					 j_str (x, "hex"), j_get (x, "subs"),
					 j_str (x, "prog"), 0);
		}
		if (err) {
			sb_put (out, "{\"error\":");
			sb_json_str (out, err);
			sb_putc (out, '}');
		} else {
			probe_out.n = 0;
			if (probe_out.s) {
				probe_out.s[0] = 0;
			}
			probe_nout = 0;
			dec_parts.n = 0;
			dec_nparts = 0;
			probe_sig = 0;
			probing = 1;
			p->probe = (int)atol (n->s);
			doing = "in a probe: its code";
			if (sigsetjmp (probe_jmp, 1) == 0) {
				(void)p->call (-30);
			}
			probing = 0;
			doing = "in a probe: putting back";
			if (probe_sig) {
				if (probe_sig < 0) {
					sb_put (out, "{\"error\":\"the probe ends "
						"the run (a runtime error)\","
						"\"signal\":0}");
				} else {
					sb_printf (out, "{\"error\":\"signal %d in "
						   "the probe\",\"signal\":%d}",
						   (int)probe_sig, (int)probe_sig);
				}
				dec_parts.n = 0;
				dec_nparts = 0;
			} else {
				sb_put (out, "{\"decisions\":[");
				if (probe_nout) {
					sb_put (out, probe_out.s);
				}
				sb_put (out, "]}");
			}
		}
		/* everything as it was */
		for (i = 0; i < p->nbases; i++) {
			unsigned char	*addr = save[i] ? base_addr (p, i) : NULL;

			if (addr) {
				memcpy (addr, save[i], (size_t)p->bases[i].size);
			}
		}
		p->stmt = stmt;
		if (glob) {
			glob->cob_exception_code = ec;
		}
	}
	sb_putc (out, ']');
	doing = "in the run";
	for (i = 0; i < 5; i++) {
		sigaction (sigs[i], &old[i], NULL);
	}
	for (i = 0; i < p->nbases; i++) {
		if (save[i]) {
			cob_free (save[i]);
		}
	}
	cob_free (save);
	cob_free (keep);
	return NULL;
}

/* A probe is the program's own function, entered once more while it is
   under way: its frame comes on top of the one in use, and the function
   of a large program has a frame of megabytes (every temporary of every
   statement, when the C compiler does not optimise).  On the stack the
   program runs on there may be no room for a second one, and a process
   that runs out of stack ends without a word.  So a probe has a stack of
   its own: a thread that the command waits for. */
struct probe_job {
	const struct jv	*cmd;
	struct sb	*out;
	const char	*err;
};

static void *
probe_thread (void *arg)
{
	struct probe_job	*j = arg;

	j->err = cmd_probe_ (j->cmd, j->out);
	return NULL;
}

/* {"cmd":"unit","from":L,"thru":M}: what a proxy (-fcobul-proxy) runs
   when it goes on from a "unit" stop: the paragraphs from label L until
   label M returns, numbered as in PROG.cobul.code.json.  Without from:
   the program itself, from its start. */
static const char *
cmd_unit (const struct jv *cmd)
{
	const struct act	*a = top_act ();
	const struct jv		*from = j_get (cmd, "from");
	const struct jv		*thru = j_get (cmd, "thru");

	if (!a) {
		return "no program is running";
	}
	if (!a->p->proxy) {
		return "the program was not compiled with -fcobul-proxy";
	}
	if (!from) {
		a->p->unit = a->p->unit_thru = 0;
		return NULL;
	}
	if (from->t != J_NUM || atol (from->s) <= 0
	 || (thru && (thru->t != J_NUM || atol (thru->s) <= 0))) {
		return "from and thru must be numbers of labels";
	}
	a->p->unit = (int)atol (from->s);
	a->p->unit_thru = thru ? (int)atol (thru->s) : a->p->unit;
	return NULL;
}

static const char *
cmd_probe (const struct jv *cmd, struct sb *out)
{
	static const size_t	sizes[] = { (size_t)1 << 30, (size_t)256 << 20,
					    (size_t)64 << 20 };
	struct probe_job	j;
	size_t			i;

	j.cmd = cmd;
	j.out = out;
	j.err = NULL;
	if (getenv ("COBUL_PROBE_SAME_STACK")) {
		return cmd_probe_ (cmd, out);	/* (to see what that does) */
	}
	for (i = 0; i < sizeof (sizes) / sizeof (sizes[0]); i++) {
		pthread_attr_t	at;
		pthread_t	t;
		int		made;

		if (pthread_attr_init (&at)) {
			break;
		}
		made = !pthread_attr_setstacksize (&at, sizes[i])
		    && !pthread_create (&t, &at, probe_thread, &j);
		pthread_attr_destroy (&at);
		if (made) {
			pthread_join (t, NULL);
			return j.err;
		}
	}
	return cmd_probe_ (cmd, out);	/* (no such stack: on this one) */
}

static const char *
cmd_set (const struct jv *cmd)
{
	const struct jv	*name = j_get (cmd, "name");
	const char	*err;

	if (!name) {
		name = j_get (cmd, "id");
	}
	if (!name) {
		name = j_get (cmd, "field");
	}
	err = set_field (name, j_get (cmd, "value"), j_str (cmd, "hex"),
			 j_get (cmd, "subs"), j_str (cmd, "prog"), 0);
	if (err) {
		return err;
	}
	/* a change after the first stop makes the run an edited run */
	if (g.nstops > 1) {
		g.edited = 1;
	} else if (tape.out) {
		/* an entry value: the tape written from this run starts
		   with it */
		tape_note_set (cmd, name);
	}
	return NULL;
}

/* "fields" of a supply: what the external operation changed besides
   its own arguments, as {"NAME": value} with value a string, a number,
   true (an 88-level name) or {"hex": "..."}.  These are part of the
   supplied result: they do not make the run edited. */
static const char *
supply_fields (const struct jv *sup, const int check_only)
{
	const struct jv	*fields = j_get (sup, "fields");
	int		i;

	if (!fields) {
		return NULL;
	}
	if (fields->t != J_OBJ) {
		return "fields must be an object: {\"NAME\": value}";
	}
	for (i = 0; i < fields->n; i++) {
		const struct jv	*v = fields->items[i];
		struct jv	name;
		const char	*err;

		memset (&name, 0, sizeof (name));
		name.t = J_STR;
		name.s = fields->keys[i];
		name.len = strlen (name.s);
		if (v->t == J_OBJ) {
			err = set_field (&name, NULL, j_str (v, "hex"), NULL,
					 j_str (sup, "prog"), check_only);
		} else {
			err = set_field (&name, v, NULL, NULL,
					 j_str (sup, "prog"), check_only);
		}
		if (err) {
			static char msg[320];
			snprintf (msg, sizeof (msg), "%s: %s", name.s, err);
			return msg;
		}
	}
	return NULL;
}

/* ---------------------------------------------------------------- */
/* events                                                            */
/* ---------------------------------------------------------------- */

static void
flush_all (void)
{
	if (g.trace) {
		fflush (g.trace);
	}
	tape_entry_flush ();
}

/* The run ends here, by the controller's doing or by the event limit.
   The trace gets a last prog_exit line that says why. */
static void
cobul_end_run (const int status, const char *how)
{
	if (g.is_copy) {
		copy_exit (status);
	}
	marks_release (1);
	if (!g.dead) {
		g.dead = 1;
		if (g.trace) {
			struct sb	b = { NULL, 0, 0 };
			struct act	*a = nacts ? &acts[0] : NULL;

			sb_printf (&b, "{\"seq\":%lu,\"ev\":\"prog_exit\"", ++g.seq);
			if (a) {
				sb_put (&b, ",\"prog\":");
				sb_json_str (&b, a->p->prog_id);
			}
			sb_printf (&b, ",\"how\":\"%s\",\"edited\":%s", how,
				   g.edited ? "true" : "false");
			if (end_detail) {
				sb_putc (&b, ',');
				sb_put (&b, end_detail);
			}
			sb_put (&b, "}\n");
			fputs (b.s, g.trace);
			sb_free (&b);
		}
		flush_all ();
	}
	cob_stop_run (status);
}

/* {"seq":N,"ev":"...","prog":"...","src":"file" */
static void
ev_begin (struct sb *b, const char *ev, const cob_cobul_prog *p)
{
	b->n = 0;
	sb_printf (b, "{\"seq\":%lu,\"ev\":\"%s\",\"prog\":", g.seq + 1, ev);
	sb_json_str (b, p->prog_id);
	sb_put (b, ",\"src\":");
	sb_json_str (b, base_name (p->nsources ? p->sources[0] : NULL));
}

/* "key":{"para":..,"section":..,"line":N[,"src":..]} */
static void
ev_loc (struct sb *b, const char *key, const cob_cobul_prog *p,
	const int para, const unsigned int stmt)
{
	const unsigned int fnum = COB_GET_FILE_NUM (stmt);

	sb_printf (b, ",\"%s\":{\"para\":", key);
	sb_json_str (b, para >= 0 ? p->paras[para].name : NULL);
	if (para >= 0 && p->paras[para].section) {
		sb_put (b, ",\"section\":");
		sb_json_str (b, p->paras[para].section);
	}
	sb_printf (b, ",\"line\":%u", COB_GET_LINE_NUM (stmt));
	if (fnum > 0 && (int)fnum < p->nsources) {
		sb_put (b, ",\"src\":");
		sb_json_str (b, base_name (p->sources[fnum]));
	}
	sb_putc (b, '}');
}

/* level: which running program the event belongs to (1 is the main
   program); depth: its open PERFORMs after the event */
static int
should_stop (const unsigned int type, const int kind, const char *to_para,
	     const int level, const int depth)
{
	const int	is_main = level == 1;
	int		i;

	if (g.fd < 0) {
		return 0;
	}
	/* the main program's start and end are always stops */
	if (is_main && (type == EV_PROG_ENTER || type == EV_PROG_EXIT)) {
		return 1;
	}
	if (g.fin_on) {
		/* stop when the paragraph "finish" was asked for has ended */
		if (type == EV_PROG_EXIT) {
			return level <= g.fin_level;
		}
		if (type != EV_BOUNDARY || level != g.fin_level) {
			return 0;
		}
		if (kind == K_RETURN) {
			return depth < g.fin_depth;
		}
		return !g.fin_by_perform && depth == g.fin_depth;
	}
	if (g.run_to) {
		return type == EV_BOUNDARY && kind != K_RETURN
		    && name_eq (to_para ? to_para : "", g.run_to);
	}
	if (!(g.stop_mask & type)) {
		return 0;
	}
	if (type == EV_BOUNDARY && g.nstop_paras) {
		for (i = 0; i < g.nstop_paras; i++) {
			if (glob_match (g.stop_paras[i], to_para ? to_para : "")) {
				return 1;
			}
		}
		return 0;
	}
	return 1;
}


/* ---------------------------------------------------------------- */
/* stage 2: marks and copies                                         */
/* ---------------------------------------------------------------- */

#ifdef	COBUL_HAVE_SOCKET

/* A copy ends here, whatever made it end.  Nothing may be flushed or
   closed on the way out except its own standard output and error: the
   COBOL files it has open are the original run's. */
static void
copy_exit (const int status)
{
	if (trial.on) {
		trial_end ();
	}
	fflush (stdout);
	fflush (stderr);
	marks_release (0);
	_exit (status);
}

/* Lets go of every mark: their paused processes end. */
static void
marks_release (const int wait)
{
	while (marks) {
		struct mark *m = marks;
		marks = m->next;
		close (m->fd);
		if (wait) {
			int st;
			while (waitpid ((pid_t)m->pid, &st, 0) < 0 && errno == EINTR) {
				;
			}
		}
		free (m);
	}
}

static int
fd_read_line (const int fd, struct sb *b)
{
	b->n = 0;
	sb_need (b, 1);
	b->s[0] = 0;
	for (;;) {
		char		c;
		const ssize_t	n = read (fd, &c, 1);
		if (n < 0 && errno == EINTR) {
			continue;
		}
		if (n <= 0) {
			return 0;
		}
		if (c == '\n') {
			return 1;
		}
		sb_putc (b, c);
	}
}

/* The same for a process that reads lines from one descriptor only
   (a mark, waiting to be asked for copies): in pieces, not a byte at a
   time.  A request for a copy can carry all the copy is to do. */
static int
fd_read_line_buffered (const int fd, struct sb *b)
{
	static char	buf[65536];
	static size_t	have = 0;
	static size_t	at = 0;

	b->n = 0;
	sb_need (b, 1);
	b->s[0] = 0;
	for (;;) {
		if (at < have) {
			const char	*nl = memchr (buf + at, '\n', have - at);
			const size_t	n = nl ? (size_t)(nl - (buf + at)) : have - at;

			sb_need (b, n);
			memcpy (b->s + b->n, buf + at, n);
			b->n += n;
			b->s[b->n] = 0;
			at += n;
			if (nl) {
				at++;
				return 1;
			}
		}
		{
			const ssize_t	n = read (fd, buf, sizeof (buf));
			if (n < 0 && errno == EINTR) {
				continue;
			}
			if (n <= 0) {
				return 0;
			}
			have = (size_t)n;
			at = 0;
		}
	}
}

static void
fd_write_all (const int fd, const char *s, size_t len)
{
	while (len) {
		const ssize_t n = write (fd, s, len);
		if (n < 0) {
			if (errno == EINTR) {
				continue;
			}
			return;
		}
		s += n;
		len -= (size_t)n;
	}
}

static void
redirect (const int fd, const char *path, const int flags)
{
	const int nfd = open (path && *path ? path : "/dev/null", flags, 0666);
	if (nfd >= 0) {
		if (nfd != fd) {
			(void)dup2 (nfd, fd);
			close (nfd);
		}
	}
}

/* This process has just been forked from a mark and becomes a copy of
   the program as it was when the mark was made. */
static void
copy_begin (const struct jv *opts, const int mark_id, const long original)
{
	const struct jv	*n = j_get (opts, "max_events");
	struct prog_rt	*rt;
	struct sb	b = { NULL, 0, 0 };

	(void)signal (SIGCHLD, SIG_DFL);
	g.is_copy = 1;
	g.copy_mark = mark_id;
	g.copy_of = original;
	g.edited = 1;		/* a copy is always an edited run */
	g.allow_io = j_bool (opts, "allow_io");
	g.max_events = 0;
	if (n && n->t == J_NUM && atol (n->s) > 0) {
		g.max_events = g.seq + (unsigned long)atol (n->s);
	}
	/* its output goes where the controller says, never to the
	   original's; the buffers are empty, they were flushed before
	   the mark was made */
	redirect (0, NULL, O_RDONLY);
	redirect (1, j_str (opts, "stdout"), O_WRONLY | O_CREAT | O_TRUNC);
	redirect (2, j_str (opts, "stderr"), O_WRONLY | O_CREAT | O_TRUNC);
	if (g.trace) {
		close (fileno (g.trace));
		g.trace = NULL;
	}
	if (tape.out) {
		/* a copy takes results from the tape, from where the marked
		   run was on it, but records none */
		close (fileno (tape.out));
		tape.out = NULL;
	}
	tape.inside = 0;
	g.trace_state = 0;
	g.nstops = 0;
	g.rlen = 0;
	g.fin_on = 0;
	g.ncollected = 0;
	g.collect_dropped = 0;
	collected.n = 0;
	if (collected.s) {
		collected.s[0] = 0;
	}
	free (g.run_to);
	g.run_to = NULL;
	/* commands the copy is to do by itself: its own, parsed again,
	   because opts is freed */
	jv_free (g.script);
	g.script = NULL;
	g.script_pos = 0;
	script_errors.n = 0;
	if (j_get (opts, "then") && j_get (opts, "then")->t == J_ARR) {
		struct sb	text = { NULL, 0, 0 };
		sb_jv (&text, j_get (opts, "then"));
		g.script = j_parse (text.s);
		sb_free (&text);
	}
	/* "changes" in a copy compares with the marked state */
	for (rt = progs; rt; rt = rt->next) {
		int	i;
		if (!rt->snap[SNAP_CTL]) {
			continue;
		}
		for (i = 0; i < rt->p->nbases; i++) {
			snap_take (rt->p, SNAP_CTL, i);
		}
	}
	ctl_connect (g.ctl_path);
	sb_put (&b, "{\"hello\":1,\"prog\":");
	sb_json_str (&b, nacts ? acts[0].p->prog_id : NULL);
	sb_printf (&b, ",\"pid\":%ld,\"fields\":", (long)getpid ());
	sb_json_str (&b, nacts ? acts[0].p->fields_file : NULL);
	sb_printf (&b, ",\"copy\":{\"mark\":%d,\"of\":%ld}}", mark_id, original);
	ctl_send_sb (&b);
	sb_free (&b);
}

/* One result of the answers put in place of another (insert: before
   it), by its place in the list the run was started with. */
static void
tape_put (const int at, const struct jv *result, const int insert)
{
	struct sb	text = { NULL, 0, 0 };
	struct jv	*e;
	int		i;

	if (at < 0 || !result || result->t != J_OBJ) {
		return;
	}
	sb_jv (&text, result);
	e = j_parse (text.s);
	sb_free (&text);
	if (at >= tape.n || insert) {
		const int	was = tape.n;
		const int	n = (at >= was ? at : was) + 1;

		tape.items = xrealloc (tape.items, sizeof (struct jv *) * n);
		for (i = was; i < n; i++) {
			tape.items[i] = NULL;
		}
		if (at < was) {
			memmove (&tape.items[at + 1], &tape.items[at],
				 sizeof (struct jv *) * (size_t)(was - at));
		}
		tape.n = n;
	} else {
		jv_free (tape.items[at]);
	}
	tape.items[at] = e;
}

/* This process has just been forked from a mark and is a trial (see
   there): cmd is the "trials" command, v the variant it is to try. */
static void
trial_begin (const struct jv *cmd, const struct jv *v, const int fd)
{
	const struct jv	*x;
	const char	*err = NULL;
	int		i;

	(void)signal (SIGCHLD, SIG_DFL);
	(void)signal (SIGPIPE, SIG_IGN);
	g.is_copy = 1;
	g.edited = 1;
	g.allow_io = 0;
	g.max_events = 0;
	x = j_get (cmd, "max_events");
	if (x && x->t == J_NUM && atol (x->s) > 0) {
		g.max_events = g.seq + (unsigned long)atol (x->s);
	}
	/* (what it writes goes nowhere, and it records nothing: the mark
	   saw to that once, in trials_run) */
	tape.inside = 0;
	g.trace_state = 0;
	g.nstops = 0;
	g.rlen = 0;
	g.fin_on = 0;
	g.ncollected = 0;
	g.collect_dropped = 0;
	collected.n = 0;
	if (collected.s) {
		collected.s[0] = 0;
	}
	free (g.run_to);
	g.run_to = NULL;
	/* it goes on by itself */
	jv_free (g.script);
	g.script = j_parse ("[{\"cmd\":\"continue\"}]");
	g.script_pos = 0;
	script_errors.n = 0;

	memset (&trial, 0, sizeof (trial));
	trial.on = 1;
	trial.fd = fd;
	trial.gate = -1;
	x = j_get (cmd, "expect");
	if (x && x->t == J_ARR) {
		trial.n = x->n;
		trial.want = xmalloc (sizeof (int) * (size_t)(x->n + 1));
		for (i = 0; i < x->n; i++) {
			trial.want[i] = x->items[i]->t == J_NUM
				? atoi (x->items[i]->s) : -1;
		}
	}
	x = j_get (cmd, "gate");
	if (x && x->t == J_NUM) {
		trial.gate = atoi (x->s);
	}
	x = j_get (cmd, "later");
	if (x && x->t == J_NUM) {
		trial.later = atoi (x->s);
	}
	if (j_str (cmd, "prog")) {
		trial.prog = xstrdup (j_str (cmd, "prog"));
	}
	/* what it is given that the run was not */
	x = j_get (v, "set");
	for (i = 0; x && x->t == J_ARR && i < x->n && !err; i++) {
		err = cmd_set (x->items[i]);
	}
	if (err) {
		sb_put (&trial.line, "{\"error\":");
		sb_json_str (&trial.line, err);
		sb_put (&trial.line, "}\n");
		trial_say ();
	}
	x = j_get (v, "patch");
	for (i = 0; x && x->t == J_ARR && i < x->n; i++) {
		const struct jv	*at = j_get (x->items[i], "at");
		if (at && at->t == J_NUM) {
			tape_put (atoi (at->s), j_get (x->items[i], "result"), 0);
		}
	}
	x = j_get (v, "insert");
	for (i = 0; x && x->t == J_ARR && i < x->n; i++) {
		const struct jv	*at = j_get (x->items[i], "at");
		if (at && at->t == J_NUM) {
			tape_put (atoi (at->s), j_get (x->items[i], "result"), 1);
		}
	}
}

/* In the mark: one trial for each variant of the command, one after the
   other, and their lines as one list on the socket to who asked.
   Returns 1 in a trial that is to go on, 0 in the mark. */
static int
trials_run (const struct jv *cmd, const int to)
{
	const struct jv	*vs = j_get (cmd, "variants");
	const struct jv	*x = j_get (cmd, "ms");
	const long	ms = x && x->t == J_NUM && atol (x->s) > 0
				? atol (x->s) : 2000;
	struct sb	out = { NULL, 0, 0 };
	struct sb	line = { NULL, 0, 0 };
	static int	quiet = 0;
	int		i;

	if (!quiet) {
		/* the trials of this mark write nowhere and record nothing:
		   set once here, each of them has it from the mark.  (A copy
		   started from the mark later sets its own.) */
		quiet = 1;
		redirect (0, NULL, O_RDONLY);
		redirect (1, NULL, O_WRONLY);
		redirect (2, NULL, O_WRONLY);
		if (g.trace) {
			close (fileno (g.trace));
			g.trace = NULL;
		}
		if (tape.out) {
			close (fileno (tape.out));
			tape.out = NULL;
		}
	}
	sb_putc (&out, '[');
	for (i = 0; vs && vs->t == J_ARR && i < vs->n; i++) {
		int		pp[2];
		pid_t		pid;
		char		buf[4096];

		if (i) {
			sb_putc (&out, ',');
		}
		if (pipe (pp) < 0) {
			sb_put (&out, "{\"error\":\"no pipe\"}");
			continue;
		}
		pid = fork ();
		if (pid == 0) {
			close (pp[0]);
			close (to);
			trial_begin (cmd, vs->items[i], pp[1]);
			sb_free (&out);
			return 1;
		}
		close (pp[1]);
		line.n = 0;
		while (pid > 0) {
			fd_set		fds;
			struct timeval	tv;
			ssize_t		n;

			FD_ZERO (&fds);
			FD_SET (pp[0], &fds);
			tv.tv_sec = ms / 1000;
			tv.tv_usec = (ms % 1000) * 1000;
			n = select (pp[0] + 1, &fds, NULL, NULL, &tv);
			if (n < 0 && errno == EINTR) {
				continue;
			}
			if (n <= 0) {
				/* it does not come to an end */
				(void)kill (pid, SIGKILL);
				line.n = 0;
				sb_put (&line, "{\"reached\":false,\"time\":true}");
				break;
			}
			n = read (pp[0], buf, sizeof (buf) - 1);
			if (n < 0 && errno == EINTR) {
				continue;
			}
			if (n <= 0) {
				break;
			}
			buf[n] = 0;
			sb_put (&line, buf);
		}
		close (pp[0]);
		while (line.n && (line.s[line.n - 1] == '\n'
				  || line.s[line.n - 1] == '\r')) {
			line.s[--line.n] = 0;
		}
		if (pid < 0) {
			sb_put (&out, "{\"error\":\"no process\"}");
		} else if (!line.n) {
			/* gone without a word: a signal */
			sb_put (&out, "{\"reached\":false,\"ended\":true,"
				      "\"signal\":true}");
		} else {
			sb_put (&out, line.s);
		}
	}
	sb_put (&out, "]\n");
	fd_write_all (to, out.s, out.n);
	sb_free (&out);
	sb_free (&line);
	return 0;
}

/* "mark": fork a process that stays paused at this stop.  Returns 0 in
   the run that asked, with the mark's id appended to the reply; returns
   1 in a copy later started from the mark, and -1 on failure. */
static int
cmd_mark (struct sb *reply)
{
	int		sv[2];
	pid_t		pid;
	struct mark	*m;
	const int	id = ++g.mark_seq;
	const long	original = (long)getpid ();

	if (socketpair (AF_UNIX, SOCK_STREAM, 0, sv) < 0) {
		return -1;
	}
	/* nothing buffered may be written twice */
	fflush (stdout);
	fflush (stderr);
	flush_all ();
	pid = fork ();
	if (pid < 0) {
		close (sv[0]);
		close (sv[1]);
		return -1;
	}
	if (pid == 0) {
		struct sb	line = { NULL, 0, 0 };

		/* the mark: wait to be asked for copies */
		close (sv[0]);
		if (g.fd >= 0) {
			close (g.fd);
			g.fd = -1;
		}
		while (marks) {
			m = marks;
			marks = m->next;
			close (m->fd);
			free (m);
		}
		(void)signal (SIGCHLD, SIG_IGN);
		(void)signal (SIGINT, SIG_DFL);
		(void)signal (SIGTERM, SIG_DFL);
		(void)signal (SIGHUP, SIG_DFL);
		(void)signal (SIGPIPE, SIG_IGN);
		for (;;) {
			pid_t	cpid;
			char	num[32];

			if (!fd_read_line_buffered (sv[1], &line)) {
				_exit (0);	/* dropped, or the run ended */
			}
			if (strstr (line.s, "\"cmd\":\"trials\"")
			 || strstr (line.s, "\"cmd\": \"trials\"")) {
				struct jv *opts = j_parse (line.s);
				const int r = trials_run (opts, sv[1]);
				jv_free (opts);
				if (r) {
					/* a trial: it goes on from here */
					close (sv[1]);
					sb_free (&line);
					return 1;
				}
				continue;
			}
			cpid = fork ();
			if (cpid == 0) {
				struct jv *opts = j_parse (line.s);
				close (sv[1]);
				(void)signal (SIGPIPE, SIG_DFL);
				copy_begin (opts, id, original);
				jv_free (opts);
				sb_free (&line);
				return 1;
			}
			snprintf (num, sizeof (num), "%ld\n", (long)cpid);
			fd_write_all (sv[1], num, strlen (num));
		}
	}
	close (sv[1]);
	m = xmalloc (sizeof (struct mark));
	m->id = id;
	m->fd = sv[0];
	m->pid = (long)pid;
	m->next = marks;
	marks = m;
	sb_printf (reply, ",\"mark\":%d", id);
	return 0;
}

static struct mark *
mark_find (const struct jv *cmd)
{
	const struct jv	*v = j_get (cmd, "mark");
	struct mark	*m;

	if (!v || v->t != J_NUM) {
		return NULL;
	}
	for (m = marks; m; m = m->next) {
		if (m->id == atoi (v->s)) {
			return m;
		}
	}
	return NULL;
}

/* "rerun": ask the mark for a copy; line is the command as received */
static const char *
cmd_rerun (const struct jv *cmd, const char *line, struct sb *reply)
{
	struct mark	*m = mark_find (cmd);
	struct sb	ans = { NULL, 0, 0 };
	long		pid;

	if (!m) {
		return "rerun needs the id of a mark made in this session";
	}
	fd_write_all (m->fd, line, strlen (line));
	fd_write_all (m->fd, "\n", 1);
	if (!fd_read_line (m->fd, &ans)) {
		sb_free (&ans);
		return "the mark is gone";
	}
	pid = atol (ans.s);
	sb_free (&ans);
	if (pid <= 0) {
		return "the copy could not be started";
	}
	sb_printf (reply, ",\"pid\":%ld", pid);
	return NULL;
}

/* "trials": the mark runs them; their lines come back as one list */
static const char *
cmd_trials (const struct jv *cmd, const char *line, struct sb *reply)
{
	struct mark	*m = mark_find (cmd);
	const struct jv	*vs = j_get (cmd, "variants");
	struct sb	ans = { NULL, 0, 0 };

	if (!m) {
		return "trials needs the id of a mark made in this session";
	}
	if (!vs || vs->t != J_ARR) {
		return "trials needs variants: a list";
	}
	fd_write_all (m->fd, line, strlen (line));
	fd_write_all (m->fd, "\n", 1);
	if (!fd_read_line (m->fd, &ans)) {
		sb_free (&ans);
		return "the mark is gone";
	}
	sb_put (reply, ",\"trials\":");
	sb_put (reply, ans.s);
	sb_free (&ans);
	return NULL;
}

/* "drop" of a mark */
static const char *
cmd_drop_mark (const struct jv *cmd)
{
	struct mark	*m = mark_find (cmd);
	struct mark	**pp;
	int		st;

	if (!m) {
		return "no such mark in this session";
	}
	for (pp = &marks; *pp != m; pp = &(*pp)->next) {
		;
	}
	*pp = m->next;
	close (m->fd);
	while (waitpid ((pid_t)m->pid, &st, 0) < 0 && errno == EINTR) {
		;
	}
	free (m);
	return NULL;
}

#else	/* !COBUL_HAVE_SOCKET */

static void copy_exit (const int status) { _exit (status); }
static void marks_release (const int wait) { (void)wait; }
static int cmd_mark (struct sb *reply) { (void)reply; return -1; }
static const char *cmd_rerun (const struct jv *cmd, const char *line,
	struct sb *reply)
{ (void)cmd; (void)line; (void)reply; return "not supported here"; }
static const char *cmd_drop_mark (const struct jv *cmd)
{ (void)cmd; return "not supported here"; }

#endif

/* The file status of a supplied result: two digits, or a 9 and any
   byte, which is how VSAM reports through a file status on z/OS.
   Returns 0 when it is neither. */
static int
supplied_status (const struct jv *cmd, unsigned char *st)
{
	const struct jv	*v = j_get (cmd, "status");

	if (!v || v->t != J_STR || v->len != 2
	 || !isdigit ((unsigned char)v->s[0])
	 || (!isdigit ((unsigned char)v->s[1]) && v->s[0] != '9')) {
		return 0;
	}
	memcpy (st, v->s, (size_t)2);
	return 1;
}

/* Waits for the controller at a stop and serves its commands until
   one resumes the program. */
static const char *
check_supply (const struct jv *cmd, const int pending)
{
	unsigned char	status[2];
	const struct jv	*v;
	const char	*err;

	if (pending != PEND_NONE) {
		err = supply_fields (cmd, 1);
		if (err) {
			return err;
		}
	}
	switch (pending) {
	case PEND_FILE:
		if (!supplied_status (cmd, status)) {
			return "a file operation is supplied with status: "
			       "two digits, as in \"00\" or \"10\"";
		}
		v = j_get (cmd, "record");
		if (v && v->t != J_STR) {
			return "record must be a string";
		}
		return NULL;
	case PEND_CALL:
		if (j_bool (cmd, "exception")) {
			return "this CALL has no ON EXCEPTION: a failure cannot "
			       "be supplied";
		}
		/* Fall through */
	case PEND_CALL_HANDLED:
		v = j_get (cmd, "args");
		if (v && v->t != J_ARR) {
			return "args must be a list";
		}
		if (v) {
			int	i;
			for (i = 0; i < v->n; i++) {
				err = check_value (v->items[i]);
				if (err) {
					return err;
				}
			}
		}
		v = j_get (cmd, "return_code");
		if (v && v->t != J_NUM) {
			return "return_code must be a number";
		}
		return NULL;
	case PEND_ACCEPT:
		v = j_get (cmd, "value");
		if (j_str (cmd, "hex")) {
			return check_value (cmd);
		}
		if (!v && j_get (cmd, "fields")) {
			return NULL;	/* only these change */
		}
		if (!v || (v->t != J_STR && v->t != J_NUM)) {
			return "an ACCEPT is supplied with value";
		}
		return NULL;
	default:
		return "supply is only for an external_pending stop";
	}
}

/* A command of a copy's own list went wrong: told with the next stop */
static void
script_error (const char *msg)
{
	if (script_errors.n) {
		sb_putc (&script_errors, ',');
	}
	sb_printf (&script_errors, "{\"cmd\":%d,\"error\":", g.script_pos - 1);
	sb_json_str (&script_errors, msg);
	sb_putc (&script_errors, '}');
}

static void	tape_set_calls (const char *s);
static unsigned int	ops_of (const char *s);

static struct jv *
jv_copy (const struct jv *v)
{
	struct sb	text = { NULL, 0, 0 };
	struct jv	*copy;

	sb_jv (&text, v);
	copy = j_parse (text.s);
	sb_free (&text);
	return copy;
}

/* "answers": the results of the CALLs to come, in order, kept by the
   program itself so that it need not stop and ask for each.
     results    one per CALL, as "supply" takes them; "name" and "line",
                when given, say which CALL it is for
     calls      which CALLs are answered, as COBUL_TAPE_CALLS has it
     otherwise  the result of a CALL whose entry is for another CALL,
                and of every CALL after the last entry (default: {})
     by_text    the same for CALLs of which the first argument tells what
                they do: [{"name":"SQL","text":"FETCH *","result":{...}}],
                the first that fits ('*': any characters)
     ops        what is answered, as COBUL_TAPE_OPS has it (default:
                call).  A file statement with no entry of its own works,
                and a READ for the next record finds the end of the file
     ends       names of programs that end the run when called
     rules      for file statements: [{"file":"DECK","stmt":"READ",
                "fields":{"CARD-NAME":{"same":"WANTED-NAME"}}}]: what
                the statement gives has in CARD-NAME what WANTED-NAME
                holds when it is done (a program that reads until it
                finds the record it wants finds it), unless the entry
                for the statement says a status that is no success or
                "free": true (given as it is: a record it does not
                want); and
                after the last entry the statement gives such a record,
                not the end of the file.  {"same":..,"at":4,"len":8}:
                those bytes of CARD-NAME only, the rest as the entry
                has the item (in hex) or empty.  Other values in
                "fields" are given when the entry says nothing of the
                item.  The statement's event has what the rule gave:
                "ruled":{"CARD-NAME":{"hex":"..."}}.
   {"off":true} ends it. */
static const char *
cmd_answers (const struct jv *cmd)
{
	const struct jv	*res = j_get (cmd, "results");
	const struct jv	*oth = j_get (cmd, "otherwise");
	const char	*calls = j_str (cmd, "calls");
	const char	*ops = j_str (cmd, "ops");
	const struct jv	*ends = j_get (cmd, "ends");
	const struct jv	*by_text = j_get (cmd, "by_text");
	const struct jv	*rules = j_get (cmd, "rules");
	int		i;

	if (ops && !ops_of (ops)) {
		return "ops is call, file, accept or all";
	}
	if (rules && rules->t != J_ARR) {
		return "rules must be a list";
	}
	for (i = 0; rules && i < rules->n; i++) {
		const struct jv	*f = j_get (rules->items[i], "fields");
		if (!j_str (rules->items[i], "file") || !f || f->t != J_OBJ) {
			return "each of rules needs file and fields";
		}
	}
	if (!j_bool (cmd, "off") && (!res || res->t != J_ARR)) {
		return "answers needs results: a list, or off: true";
	}
	if (oth && oth->t != J_OBJ) {
		return "otherwise must be an object";
	}
	if (by_text && by_text->t != J_ARR) {
		return "by_text must be a list";
	}
	for (i = 0; by_text && i < by_text->n; i++) {
		const struct jv	*r = j_get (by_text->items[i], "result");
		if (!j_str (by_text->items[i], "name")
		 || !j_str (by_text->items[i], "text") || !r || r->t != J_OBJ) {
			return "each of by_text needs name, text and result";
		}
	}
	for (i = 0; res && i < res->n; i++) {
		if (res->items[i]->t != J_OBJ) {
			return "each result must be an object";
		}
	}
	for (i = tape.pos; i < tape.n; i++) {
		jv_free (tape.items[i]);
	}
	free (tape.items);
	tape.items = NULL;
	tape.n = 0;
	tape.pos = 0;
	for (i = 0; i < tape.ncalls; i++) {
		free (tape.calls[i]);
	}
	free (tape.calls);
	tape.calls = NULL;
	tape.ncalls = 0;
	free (tape.otherwise);
	tape.otherwise = NULL;
	jv_free (tape.by_text);
	tape.by_text = NULL;
	jv_free (tape.rules);
	tape.rules = NULL;
	for (i = 0; i < tape.nends; i++) {
		free (tape.ends[i]);
	}
	free (tape.ends);
	tape.ends = NULL;
	tape.nends = 0;
	tape.on = 0;
	tape.lenient = 0;
	if (j_bool (cmd, "off")) {
		return NULL;
	}
	tape.items = xmalloc (sizeof (struct jv *) * (size_t)(res->n + 1));
	for (i = 0; i < res->n; i++) {
		tape.items[tape.n++] = jv_copy (res->items[i]);
	}
	if (oth) {
		struct sb	text = { NULL, 0, 0 };
		sb_jv (&text, oth);
		tape.otherwise = text.s;
	}
	if (by_text) {
		tape.by_text = jv_copy (by_text);
	}
	if (rules && rules->n) {
		tape.rules = jv_copy (rules);
	}
	if (calls) {
		tape_set_calls (calls);
	}
	if (ends && ends->t == J_ARR && ends->n) {
		tape.ends = xmalloc (sizeof (char *) * (size_t)ends->n);
		for (i = 0; i < ends->n; i++) {
			if (ends->items[i]->t == J_STR) {
				tape.ends[tape.nends++] = xstrdup (ends->items[i]->s);
			}
		}
	}
	tape.ops = ops ? ops_of (ops) : TAPE_CALL;
	tape.on = 1;
	tape.lenient = 1;
	return NULL;
}

/* pending: PEND_xxx when this is the stop before an external operation.
   Such a stop does not end a run_to or finish that is under way. */
static void
do_stop (const struct sb *ev, const int pending)
{
	struct sb	b = { NULL, 0, 0 };

	if (trial.on) {
		trial_end ();		/* there is nobody to ask */
	}
	if (!pending) {
		free (g.run_to);
		g.run_to = NULL;
		g.fin_on = 0;
	}
	flush_all ();
again:
	if (g.script && g.script_pos < g.script->n) {
		/* a copy started with commands to do: it says nothing of
		   this stop, the controller hears of the next one */
		goto commands;
	}
	b.n = 0;
	sb_printf (&b, "{\"stop\":%lu,\"event\":", ++g.nstops);
	sb_put (&b, ev->s);
	if (script_errors.n) {
		sb_put (&b, ",\"script_errors\":[");
		sb_put (&b, script_errors.s);
		sb_putc (&b, ']');
		script_errors.n = 0;
		script_errors.s[0] = 0;
	}
	if (g.ncollected || g.collect_dropped) {
		/* the events since the previous stop that were asked to be
		   collected rather than stopped at */
		sb_put (&b, ",\"collected\":[");
		if (collected.s) {
			sb_put (&b, collected.s);
		}
		sb_putc (&b, ']');
		if (g.collect_dropped) {
			sb_printf (&b, ",\"collected_dropped\":%d",
				   g.collect_dropped);
		}
		collected.n = 0;
		if (collected.s) {
			collected.s[0] = 0;
		}
		g.ncollected = 0;
		g.collect_dropped = 0;
	}
	sb_putc (&b, '}');
	ctl_send_sb (&b);

commands:
	for (;;) {
		/* the next command: of the copy's own list while that
		   lasts (no reply is sent for those), then the controller's */
		const int	own = g.script && g.script_pos < g.script->n;
		char		*line = own ? NULL : ctl_readline ();
		struct jv	*cmd;
		const char	*name;
		const char	*err = NULL;
		int		resume = 0;

		if (own) {
			cmd = g.script->items[g.script_pos];
			g.script->items[g.script_pos++] = NULL;
		} else {
			cmd = j_parse (line);
		}
		name = j_str (cmd, "cmd");
		if (!cmd || cmd->t != J_OBJ || !name) {
			jv_free (cmd);
			if (own) {
				script_error ("not a command");
				continue;
			}
#ifdef	COBUL_HAVE_SOCKET
			ctl_lost ("message from the controller cannot be parsed");
#endif
			break;
		}
		reply_ok (&b, cmd);
		if (own && (!strcmp (name, "supply") || !strcmp (name, "mark")
			 || !strcmp (name, "rerun") || !strcmp (name, "drop")
			 || !strcmp (name, "trials") || !strcmp (name, "kill"))) {
			err = "not a command a copy can be started with";
		} else if (!strcmp (name, "continue")) {
			resume = 1;
		} else if (!strcmp (name, "supply")) {
			err = check_supply (cmd, pending);
			if (!err) {
				/* kept for the operation that is waiting */
				sb_putc (&b, '}');
				ctl_send_sb (&b);
				g.supply = cmd;
				break;
			}
		} else if (!strcmp (name, "run_to")) {
			const char *para = j_str (cmd, "para");
			if (!para) {
				err = "run_to needs para";
			} else {
				free (g.run_to);
				g.run_to = xstrdup (para);
				g.fin_on = 0;
				resume = 1;
			}
		} else if (!strcmp (name, "finish")) {
			if (g.ls_type == EV_PROG_EXIT) {
				err = "the program is ending: nothing to finish";
			} else {
				free (g.run_to);
				g.run_to = NULL;
				g.fin_on = 1;
				g.fin_level = g.ls_level;
				g.fin_depth = g.ls_depth;
				g.fin_by_perform = g.ls_type == EV_BOUNDARY
						&& g.ls_kind == K_PERFORM;
				resume = 1;
			}
		} else if (!strcmp (name, "mark")) {
			const int r = cmd_mark (&b);
			if (r > 0) {
				/* a copy starts here, at the marked stop */
				jv_free (cmd);
				goto again;
			}
			if (r < 0) {
				err = "the program could not be marked";
			}
		} else if (!strcmp (name, "rerun")) {
			err = cmd_rerun (cmd, line, &b);
		} else if (!strcmp (name, "trials")) {
			err = cmd_trials (cmd, line, &b);
		} else if (!strcmp (name, "drop")) {
			if (j_get (cmd, "mark")) {
				err = cmd_drop_mark (cmd);
			} else if (g.is_copy) {
				sb_putc (&b, '}');
				ctl_send_sb (&b);
				copy_exit (0);
			} else {
				err = "drop ends a copy or releases a mark; "
				      "this is the original run (use kill)";
			}
		} else if (!strcmp (name, "stops")) {
			err = cmd_stops (cmd);
		} else if (!strcmp (name, "answers")) {
			err = cmd_answers (cmd);
		} else if (!strcmp (name, "get")) {
			err = cmd_get (cmd, &b);
		} else if (!strcmp (name, "set")) {
			err = cmd_set (cmd);
		} else if (!strcmp (name, "probe")) {
			err = cmd_probe (cmd, &b);
		} else if (!strcmp (name, "unit")) {
			err = cmd_unit (cmd);
		} else if (!strcmp (name, "changes")) {
			int count = 0;
			sb_put (&b, ",\"fields\":[");
			changes_collect (&b, SNAP_CTL, j_bool (cmd, "raw"),
					 j_bool (cmd, "groups"), &count);
			sb_putc (&b, ']');
		} else if (!strcmp (name, "performs")) {
			const struct act *a = top_act ();
			sb_put (&b, ",\"open_performs\":");
			if (a) {
				sb_open_performs (&b, a);
			} else {
				sb_put (&b, "[]");
			}
		} else if (!strcmp (name, "flush")) {
			fflush (stdout);
			fflush (stderr);
		} else if (!strcmp (name, "kill")) {
			sb_putc (&b, '}');
			ctl_send_sb (&b);
			jv_free (cmd);
			sb_free (&b);
			cobul_end_run (COBUL_EXIT_CTL, "killed");
		} else {
			err = "unknown command";
		}
		if (own) {
			if (err) {
				script_error (err);
			}
			jv_free (cmd);
			if (resume) {
				/* the list ends with the command that resumes */
				g.script_pos = g.script->n;
				break;
			}
			if (g.script_pos >= g.script->n) {
				/* nothing resumed: this stop after all */
				goto again;
			}
			continue;
		}
		if (err) {
			reply_err (&b, cmd, err);
		}
		sb_putc (&b, '}');
		ctl_send_sb (&b);
		jv_free (cmd);
		if (resume) {
			break;
		}
	}
	sb_free (&b);
}

/* Finishes an event: numbers it, writes it to the trace, and stops
   if the controller asked to stop here. */
static void
ev_emit (struct sb *b, const unsigned int type, const int kind,
	 const char *to_para, const int level, const int depth)
{
	if (g.max_events && g.seq >= g.max_events) {
		cobul_end_run (COBUL_EXIT_LIMIT, "event_limit");
	}
	g.seq++;
	if (trial.on) {
		return;			/* a trial tells nobody */
	}
	if (g.trace_state && type == EV_BOUNDARY && g.trace) {
		int count = 0;
		sb_put (b, ",\"changes\":[");
		changes_collect (b, SNAP_TRACE, 0, 0, &count);
		sb_putc (b, ']');
	}
	if (context.n && level > 0 && level <= nacts
	 && ((g.collect_mask | g.stop_mask) & type)
	 && !strcmp (acts[level - 1].p->prog_id, context.prog)) {
		context_put (b, acts[level - 1].p);
	}
	sb_putc (b, '}');
	if (g.trace) {
		fputs (b->s, g.trace);
		fputc ('\n', g.trace);
	}
	if (should_stop (type, kind, to_para, level, depth)) {
		g.ls_type = type;
		g.ls_kind = kind;
		g.ls_level = level;
		g.ls_depth = depth;
		do_stop (b, PEND_NONE);
	} else if (g.fd >= 0 && (g.collect_mask & type)) {
		/* (a run with a limit of its own makes no more than that:
		   this one is for a run that has none) */
		if (g.ncollected >= COBUL_MAX_COLLECTED && !g.max_events) {
			g.collect_dropped++;
		} else {
			if (g.ncollected++) {
				sb_putc (&collected, ',');
			}
			sb_put (&collected, b->s);
		}
	}
}

/* ---------------------------------------------------------------- */
/* set-up                                                            */
/* ---------------------------------------------------------------- */

static void
cobul_init (void)
{
	const char	*s;

	g.inited = 1;
	s = getenv ("COBUL_TRACE");
	if (s && *s) {
		g.trace = fopen (s, "w");
		if (!g.trace) {
			fprintf (stderr, "cobul: cannot write trace file %s: %s\n",
				 s, strerror (errno));
			exit (COBUL_EXIT_CTL);
		}
		(void)setvbuf (g.trace, NULL, _IOFBF, 1 << 16);
#ifdef	COBUL_HAVE_SOCKET
		(void)fcntl (fileno (g.trace), F_SETFD, FD_CLOEXEC);
#endif
		g.enabled = 1;
	}
	s = getenv ("COBUL_TRACE_STATE");
	if (s && !strcmp (s, "changes")) {
		g.trace_state = 1;
	}
	s = getenv ("COBUL_MAX_EVENTS");
	if (s && *s) {
		g.max_events = strtoul (s, NULL, 10);
		if (g.max_events) {
			g.enabled = 1;
		}
	}
	s = getenv ("COBUL_CTL");
	if (s && *s) {
		ctl_connect (s);
		g.enabled = 1;
	}
	s = getenv ("COBUL_TAPE");
	if (s && *s) {
		tape_load (s);
		g.enabled = 1;
	}
	s = getenv ("COBUL_TAPE_OUT");
	if (s && *s) {
		tape.out = fopen (s, "w");
		if (!tape.out) {
			fprintf (stderr, "cobul: cannot write tape %s: %s\n",
				 s, strerror (errno));
			exit (COBUL_EXIT_TAPE);
		}
#ifdef	COBUL_HAVE_SOCKET
		(void)fcntl (fileno (tape.out), F_SETFD, FD_CLOEXEC);
#endif
		g.enabled = 1;
	}
	if (tape.on || tape.out) {
		s = getenv ("COBUL_TAPE_OPS");
		tape_set_ops (s && *s ? s : "call");
		s = getenv ("COBUL_TAPE_CALLS");
		if (s && *s) {
			tape_set_calls (s);
		}
	}
}

void
cob_cobul_register (cob_cobul_prog *p)
{
	struct prog_rt	*rt;
	int		i;

	if (!g.inited) {
		cobul_init ();
	}
	if (!g.enabled) {
		p->on = 0;
		return;
	}
	for (rt = progs; rt; rt = rt->next) {
		if (rt->p == p) {
			p->on = 1;
			return;
		}
	}
	rt = xmalloc (sizeof (struct prog_rt));
	rt->p = p;
	rt->quiet_gen = 0;
	rt->quiet = NULL;
	rt->ndims = xmalloc ((size_t)p->nfields + 1);
	rt->dims = xmalloc (sizeof (int[COBUL_MAX_DIMS]) * (size_t)(p->nfields + 1));
	for (i = 0; i < p->nfields; i++) {
		/* OCCURS levels: those of the parent, then its own */
		const int	parent = p->fields[i].parent;
		int		n = 0;

		if (parent >= 0) {
			n = rt->ndims[parent];
			memcpy (rt->dims[i], rt->dims[parent],
				sizeof (int) * (size_t)n);
		}
		if (p->fields[i].occurs > 0 && n < COBUL_MAX_DIMS) {
			rt->dims[i][n++] = i;
		}
		rt->ndims[i] = (unsigned char)n;
	}
	/* keep registration order: the main program first */
	if (!progs) {
		progs = rt;
	} else {
		struct prog_rt *last = progs;
		while (last->next) {
			last = last->next;
		}
		last->next = rt;
	}
	p->rt = rt;
	p->on = 1;
}

/* ---------------------------------------------------------------- */
/* hooks called by generated code                                    */
/* ---------------------------------------------------------------- */

static void
act_push (cob_cobul_prog *p)
{
	struct act	*a;

	if (nacts == acts_alloc) {
		acts_alloc = acts_alloc * 2 + 8;
		acts = xrealloc (acts, sizeof (struct act) * (size_t)acts_alloc);
	}
	a = &acts[nacts++];
	memset (a, 0, sizeof (*a));
	a->p = p;
	a->cur_para = -1;
	rt_of (p)->active++;
}

static void
act_pop (void)
{
	struct act	*a = &acts[--nacts];
	int		i;

	rt_of (a->p)->active--;
	if (a->rec_real) {
		tape.inside--;
	}
	free (a->sup_fields);
	free (a->frames);
	free (a->call_name);
	free (a->call_fields);
	for (i = 0; i < a->call_nargs; i++) {
		free (a->call_before[i]);
	}
	free (a->call_before);
}

void
cob_cobul_enter (cob_cobul_prog *p, const int para)
{
	struct sb	b = { NULL, 0, 0 };
	struct act	*caller = top_act ();
	struct act	*a;
	const int	is_main = nacts == 0;

	if (g.dead || !p->rt) {
		return;
	}
	if (caller && caller->call_pending) {
		caller->call_entered = 1;
	}
	act_push (p);
	a = top_act ();
	a->cur_para = para;
	a->at_entry = para >= 0;
	p->stmt = para >= 0 ? p->paras[para].stmt : 0;

	/* the initial values are what "changes" compares with */
	if (g.fd >= 0) {
		snap_baseline (p, SNAP_CTL);
		if (!g.hello_sent) {
			g.hello_sent = 1;
			sb_put (&b, "{\"hello\":1,\"prog\":");
			sb_json_str (&b, p->prog_id);
			sb_printf (&b, ",\"pid\":%ld,\"fields\":", (long)getpid ());
			sb_json_str (&b, p->fields_file);
			sb_putc (&b, '}');
			ctl_send_sb (&b);
		}
	}
	if (g.trace_state && g.trace) {
		snap_baseline (p, SNAP_TRACE);
	}
	if (is_main) {
		tape_entry_values ();
	}

	ev_begin (&b, "prog_enter", p);
	ev_loc (&b, "to", p, para, p->stmt);
	if (!is_main) {
		int	i;
		sb_put (&b, ",\"caller\":");
		sb_json_str (&b, acts[nacts - 2].p->prog_id);
		sb_put (&b, ",\"args\":[");
		for (i = 0; i < p->nusing; i++) {
			const int	idx = p->using[i];
			cob_field	f;
			if (i) {
				sb_putc (&b, ',');
			}
			sb_put (&b, "{\"name\":");
			sb_json_str (&b, p->fields[idx].name);
			sb_putc (&b, ',');
			field_cob (p, idx, field_addr (p, idx, NULL), &f);
			if (!f.data) {
				sb_put (&b, "\"value\":null,\"available\":false");
			} else if (arg_left_out (&f)) {
				sb_put (&b, "\"value\":null,\"left_out\":true");
			} else {
				fmt_value_member (&b, &f, 0);
			}
			sb_putc (&b, '}');
		}
		sb_putc (&b, ']');
	}
	ev_emit (&b, EV_PROG_ENTER, K_NONE,
		 para >= 0 ? p->paras[para].name : NULL, nacts, 0);
	sb_free (&b);
}

/* value of a program's RETURN-CODE */
static int
return_code_of (const cob_cobul_prog *p)
{
	if (p->return_code >= 0) {
		const unsigned char *a = field_addr (p, p->return_code, NULL);
		if (a) {
			int v;
			memcpy (&v, a, sizeof (v));
			return v;
		}
	}
	return 0;
}

static void
emit_prog_exit (struct act *a, const int how, const int rc)
{
	struct sb	b = { NULL, 0, 0 };
	const int	is_main = a == &acts[0];

	ev_begin (&b, "prog_exit", a->p);
	ev_loc (&b, "from", a->p, a->cur_para, a->p->stmt);
	sb_printf (&b, ",\"how\":\"%s\",\"return_code\":%d", how_names[how], rc);
	if (is_main) {
		sb_printf (&b, ",\"edited\":%s", g.edited ? "true" : "false");
		if (tape.on) {
			/* entries the run did not take */
			sb_printf (&b, ",\"tape_left\":%d", tape.n - tape.pos);
		}
	}
	ev_emit (&b, EV_PROG_EXIT, K_NONE, NULL, (int)(a - acts) + 1, a->depth);
	sb_free (&b);
}

void
cob_cobul_how (cob_cobul_prog *p, const int how)
{
	struct act *a = find_act (p);
	if (a) {
		a->how = how;
	}
}

void
cob_cobul_exit (cob_cobul_prog *p, const int rc)
{
	struct act *a = top_act ();

	if (g.dead || !a || a->p != p) {
		return;
	}
	emit_prog_exit (a, a->how, rc);
	act_pop ();
	if (nacts == 0) {
		if (g.is_copy) {
			copy_exit (return_code_of (p));
		}
		flush_all ();
	}
}

/* STOP RUN: every running program ends, the innermost first */
void
cob_cobul_stop_run (cob_cobul_prog *p, const int rc)
{
	if (g.dead || !find_act (p)) {
		return;
	}
	while (nacts) {
		struct act *a = top_act ();
		emit_prog_exit (a, COB_COBUL_HOW_STOP_RUN,
				a->p == p ? rc : return_code_of (a->p));
		act_pop ();
	}
	if (g.is_copy) {
		copy_exit (rc);
	}
	flush_all ();
}

/* The runtime is shutting down.  Programs still running did not end
   by themselves: report them as abended. */
void
cob_cobul_terminate (const int in_signal)
{
	if (!g.enabled) {
		return;
	}
	if (in_signal) {
		/* not safe to do more than give up */
		g.dead = 1;
		if (g.is_copy) {
			/* ... and say so to who asked: the signal, and what
			   the copy was doing (write() is all that is used) */
			if (g.fd >= 0) {
				char		msg[160];
				const char	*a = "{\"ok\":false,\"fatal\":true,"
						     "\"error\":\"the copy ended on "
						     "signal ";
				const char	*w = doing;
				size_t		n = 0;
				int		sig = in_signal, div = 100;

				while (*a && n < sizeof (msg) - 1) {
					msg[n++] = *a++;
				}
				for (; div; div /= 10) {
					if (sig >= div || div == 1) {
						msg[n++] = (char)('0' + sig / div % 10);
					}
				}
				msg[n++] = ' ';
				while (*w && n < sizeof (msg) - 5) {
					msg[n++] = *w++;
				}
				msg[n++] = '"';
				msg[n++] = '}';
				msg[n++] = '\n';
				if (write (g.fd, msg, n) < 0) {
					/* (nobody to tell) */
				}
			}
			_exit (1);
		}
		return;
	}
	if (!g.dead) {
		while (nacts) {
			struct act *a = top_act ();
			emit_prog_exit (a, COB_COBUL_HOW_ABEND,
					return_code_of (a->p));
			act_pop ();
		}
		g.dead = 1;
	}
	if (g.is_copy) {
		copy_exit (1);
	}
	marks_release (1);
	flush_all ();
}

void
cob_cobul_paragraph (cob_cobul_prog *p, const int para)
{
	struct act	*a = find_act (p);
	struct sb	b = { NULL, 0, 0 };
	int		kind;
	unsigned int	from_stmt;

	if (g.dead || !a) {
		return;
	}
	if (a->at_entry) {
		a->at_entry = 0;
		if (a->pend == K_NONE && a->cur_para == para) {
			/* the first paragraph, already named by prog_enter */
			return;
		}
	}
	kind = a->pend ? a->pend : K_FALL;
	from_stmt = a->pend ? a->pend_stmt : p->stmt;
	a->pend = K_NONE;

	ev_begin (&b, "boundary", p);
	sb_printf (&b, ",\"kind\":\"%s\"", kind_names[kind]);
	if (kind == K_GOTO_ALTERED) {
		sb_put (&b, ",\"altered\":true");
	}
	if (kind == K_PERFORM && a->pend_flags) {
		sb_put (&b, ",\"declarative\":true");
	}
	ev_loc (&b, "from", p, a->cur_para, from_stmt);
	ev_loc (&b, "to", p, para, p->paras[para].stmt);
	sb_printf (&b, ",\"depth\":%d", a->depth);
	if (g.open_performs) {
		sb_put (&b, ",\"open_performs\":");
		sb_open_performs (&b, a);
	}
	a->cur_para = para;
	p->stmt = p->paras[para].stmt;
	ev_emit (&b, EV_BOUNDARY, kind, p->paras[para].name,
		 (int)(a - acts) + 1, a->depth);
	sb_free (&b);
}

/* Just before the jump of a PERFORM.  depth is the number of open
   PERFORMs including this one; ends_at names the paragraph or section
   the range ends at; flags is 1 for a USE procedure. */
void
cob_cobul_perform (cob_cobul_prog *p, const int depth,
		   const unsigned int stmt, const int flags,
		   const char *ends_at)
{
	struct act	*a = find_act (p);

	if (g.dead || !a || depth < 1) {
		return;
	}
	if (depth >= a->frames_alloc) {
		a->frames_alloc = depth * 2 + 16;
		a->frames = xrealloc (a->frames,
			sizeof (struct pframe) * (size_t)a->frames_alloc);
	}
	a->frames[depth].from_para = a->cur_para;
	a->frames[depth].stmt = stmt;
	a->frames[depth].ends_at = ends_at;
	a->depth = depth;
	a->pend = K_PERFORM;
	a->pend_stmt = stmt;
	a->pend_flags = flags;
}

/* Just before the jump of a GO TO */
void
cob_cobul_goto (cob_cobul_prog *p, const unsigned int stmt, const int altered)
{
	struct act	*a = find_act (p);

	if (g.dead || !a) {
		return;
	}
	a->pend = altered ? K_GOTO_ALTERED : K_GOTO;
	a->pend_stmt = stmt;
	a->pend_flags = 0;
}

/* A performed range has ended; depth is the PERFORM being closed. */
void
cob_cobul_return (cob_cobul_prog *p, const int depth)
{
	struct act	*a = find_act (p);
	struct sb	b = { NULL, 0, 0 };
	struct pframe	*f;
	const char	*to;

	if (g.dead || !a || depth < 1 || depth >= a->frames_alloc) {
		return;
	}
	f = &a->frames[depth];
	a->depth = depth - 1;
	a->pend = K_NONE;

	ev_begin (&b, "boundary", p);
	sb_put (&b, ",\"kind\":\"return\"");
	ev_loc (&b, "from", p, a->cur_para, p->stmt);
	ev_loc (&b, "to", p, f->from_para, f->stmt);
	sb_printf (&b, ",\"depth\":%d", a->depth);
	if (g.open_performs) {
		sb_put (&b, ",\"open_performs\":");
		sb_open_performs (&b, a);
	}
	a->cur_para = f->from_para;
	p->stmt = f->stmt;
	to = f->from_para >= 0 ? p->paras[f->from_para].name : NULL;
	ev_emit (&b, EV_BOUNDARY, K_RETURN, to, (int)(a - acts) + 1, a->depth);
	sb_free (&b);
}

/* ,"at":{...} of an external operation */
static void
ev_at (struct sb *b, const struct act *a)
{
	ev_loc (b, "at", a->p, a->cur_para, a->p->stmt);
}

/* The data item of program p that occupies exactly these bytes, as a
   JSON string, or null.  Used to tell a controller which variable a
   CALL argument or an ACCEPT target is.  Items in tables are not
   looked for. */
static void
sb_field_at (struct sb *b, const cob_cobul_prog *p, const cob_field *f)
{
	const struct prog_rt	*rt = rt_of (p);
	int			i;
	int			found = -1;
	int			pass;

	/* an item that REDEFINES another has the same bytes: the item
	   itself is looked for first, a redefinition only if there is
	   none */
	for (pass = 0; pass < 2 && found < 0 && rt && f && f->data; pass++) {
		for (i = 0; i < p->nfields; i++) {
			if (pass == 0
			 && (p->fields[i].flags & COB_COBUL_FLD_REDEFINES)) {
				continue;
			}
			if (rt->ndims[i] == 0
			 && (size_t)p->fields[i].size == f->size
			 && field_addr (p, i, NULL) == f->data) {
				found = i;
				/* of a group and its only item, the item */
				if (!(p->fields[i].flags & COB_COBUL_FLD_GROUP)) {
					break;
				}
			}
		}
	}
	if (found < 0) {
		sb_put (b, "null");
	} else {
		sb_json_str (b, p->fields[found].name);
	}
}

/* Is the controller to be asked before external operations? */
static int
pending_wanted (void)
{
	return g.fd >= 0 && !g.dead && (g.stop_mask & EV_PENDING);
}

/* {"ev":"external_pending","prog":..,"src":..,"op":"..","at":{..}
   It has no seq: it is not an event of the trace, only a stop. */
static void
pending_begin (struct sb *b, const struct act *a, const char *op)
{
	b->n = 0;
	sb_put (b, "{\"ev\":\"external_pending\",\"prog\":");
	sb_json_str (b, a->p->prog_id);
	sb_put (b, ",\"src\":");
	sb_json_str (b, base_name (a->p->nsources ? a->p->sources[0] : NULL));
	sb_printf (b, ",\"op\":\"%s\"", op);
	ev_at (b, a);
}

/* Stops before an external operation.  Returns what the controller
   supplied, or NULL when the operation is to happen. */
static struct jv *
pending_stop (struct sb *b, const struct act *a, const int kind)
{
	sb_putc (b, '}');
	g.supply = NULL;
	g.ls_type = EV_PENDING;
	g.ls_kind = K_NONE;
	g.ls_level = (int)(a - acts) + 1;
	g.ls_depth = a->depth;
	do_stop (b, kind);
	return g.supply;
}

/* bytes of a supplied value: "hex" or the string itself */
static unsigned char *
supplied_bytes (const struct jv *v, size_t *len)
{
	unsigned char	*out;

	if (!v || v->t != J_STR) {
		return NULL;
	}
	out = xmalloc (v->len + 1);
	memcpy (out, v->s, v->len);
	*len = v->len;
	return out;
}

/* ---------------------------------------------------------------- */
/* the tape (COBUL_TAPE, COBUL_TAPE_OUT)                             */
/* ---------------------------------------------------------------- */

/* Is this kind of operation one the tape is for?  COBUL_TAPE_CALLS
   narrows the CALLs by name: "A,B*" only those, "!C" all but that. */
static int
tape_covers (const unsigned int op, const char *name)
{
	int	i;
	int	any = 0;
	int	hit = 0;

	if (!(tape.ops & op)) {
		return 0;
	}
	if (op != TAPE_CALL || !tape.ncalls || !name) {
		return 1;
	}
	for (i = 0; i < tape.ncalls; i++) {
		const char *pat = tape.calls[i];
		if (pat[0] == '!') {
			if (glob_match (pat + 1, name)) {
				return 0;
			}
		} else {
			any = 1;
			if (glob_match (pat, name)) {
				hit = 1;
			}
		}
	}
	return hit || !any;
}

/* Is anyone to be asked for the result of this operation? */
static int
ext_asked (const unsigned int op, const char *name)
{
	return pending_wanted () || (tape.on && tape_covers (op, name));
}

/* A parsed JSON value, written out again */
static void
sb_jv (struct sb *b, const struct jv *v)
{
	int	i;

	switch (v->t) {
	case J_BOOL:
		sb_put (b, v->b ? "true" : "false");
		break;
	case J_NUM:
		sb_put (b, v->s);
		break;
	case J_STR:
		sb_json_bytes (b, (const unsigned char *)v->s, v->len);
		break;
	case J_ARR:
		sb_putc (b, '[');
		for (i = 0; i < v->n; i++) {
			if (i) {
				sb_putc (b, ',');
			}
			sb_jv (b, v->items[i]);
		}
		sb_putc (b, ']');
		break;
	case J_OBJ:
		sb_putc (b, '{');
		for (i = 0; i < v->n; i++) {
			if (i) {
				sb_putc (b, ',');
			}
			sb_json_str (b, v->keys[i]);
			sb_putc (b, ':');
			sb_jv (b, v->items[i]);
		}
		sb_putc (b, '}');
		break;
	default:
		sb_put (b, "null");
		break;
	}
}

/* Reads the tape: a JSON object on each line, empty lines apart. */
static void
tape_load (const char *path)
{
	FILE		*fp = fopen (path, "r");
	struct sb	text = { NULL, 0, 0 };
	char		*line;
	int		c;
	int		lineno = 0;
	int		alloc = 0;

	if (!fp) {
		fprintf (stderr, "cobul: cannot read tape %s: %s\n", path,
			 strerror (errno));
		exit (COBUL_EXIT_TAPE);
	}
	while ((c = fgetc (fp)) != EOF) {
		sb_putc (&text, c ? c : ' ');
	}
	fclose (fp);
	sb_putc (&text, '\n');
	for (line = text.s; *line; ) {
		char		*end = strchr (line, '\n');
		const char	*q;

		*end = 0;
		lineno++;
		for (q = line; *q == ' ' || *q == '\t' || *q == '\r'; q++) {
			;
		}
		if (*q) {
			struct jv *v = j_parse (line);
			if (!v || v->t != J_OBJ) {
				fprintf (stderr, "cobul: tape %s, line %d: not a "
					 "JSON object\n", path, lineno);
				exit (COBUL_EXIT_TAPE);
			}
			if (tape.n == alloc) {
				alloc = alloc * 2 + 16;
				tape.items = xrealloc (tape.items,
					sizeof (struct jv *) * (size_t)alloc);
			}
			if (tape.n == 0 && !tape.entry && j_str (v, "op")
			 && !strcmp (j_str (v, "op"), "entry")) {
				tape.entry = v;
			} else {
				tape.items[tape.n++] = v;
			}
		}
		line = end + 1;
	}
	sb_free (&text);
	tape.on = 1;
}

/* The main program is starting: its entry values, from the tape's
   {"op":"entry","fields":{"NAME": value}} line.  They are set as a
   controller sets them at the first stop: the run is not edited. */
static void
tape_entry_values (void)
{
	const char	*err;

	if (!tape.entry) {
		return;
	}
	err = supply_fields (tape.entry, 1);
	if (err) {
		tape_stop (NULL, "tape_mismatch", err);
	}
	(void)supply_fields (tape.entry, 0);
	jv_free (tape.entry);
	tape.entry = NULL;
}

/* The controller set an entry value: keep it as "NAME": value for the
   first line of the tape being written. */
static void
tape_note_set (const struct jv *cmd, const struct jv *name)
{
	const struct jv	*subs = j_get (cmd, "subs");
	const char	*hex = j_str (cmd, "hex");
	const char	*prog = j_str (cmd, "prog");
	struct sb	key = { NULL, 0, 0 };
	int		i;

	if (name->t == J_NUM) {
		sb_printf (&key, "#%d", atoi (name->s));
	} else {
		sb_put (&key, name->s);
	}
	if (subs && subs->t == J_ARR && subs->n) {
		sb_putc (&key, '(');
		for (i = 0; i < subs->n; i++) {
			sb_printf (&key, "%s%d", i ? "," : "",
				   subs->items[i]->t == J_NUM
				   ? atoi (subs->items[i]->s) : 0);
		}
		sb_putc (&key, ')');
	}
	if (tape_sets.n) {
		sb_putc (&tape_sets, ',');
	}
	sb_json_str (&tape_sets, key.s);
	sb_putc (&tape_sets, ':');
	if (hex) {
		sb_put (&tape_sets, "{\"hex\":");
		sb_json_str (&tape_sets, hex);
		sb_putc (&tape_sets, '}');
	} else {
		sb_jv (&tape_sets, j_get (cmd, "value"));
	}
	sb_free (&key);
	if (prog) {
		free (tape_sets_prog);
		tape_sets_prog = xstrdup (prog);
	}
}

/* Writes the entry values kept by tape_note_set, before anything else
   goes on the tape. */
static void
tape_entry_flush (void)
{
	if (!tape.out || !tape_sets.n) {
		return;
	}
	fputs ("{\"op\":\"entry\",\"fields\":{", tape.out);
	fputs (tape_sets.s, tape.out);
	fputc ('}', tape.out);
	if (tape_sets_prog) {
		struct sb	b = { NULL, 0, 0 };
		sb_put (&b, ",\"prog\":");
		sb_json_str (&b, tape_sets_prog);
		fputs (b.s, tape.out);
		sb_free (&b);
	}
	fputs ("}\n", tape.out);
	fflush (tape.out);
	tape_sets.n = 0;
	tape_sets.s[0] = 0;
}

/* "call,file": the kinds of operation named, 0 when one is unknown */
static unsigned int
ops_of (const char *s)
{
	char		*copy = xstrdup (s);
	char		*tok;
	unsigned int	ops = 0;

	for (tok = strtok (copy, ", "); tok; tok = strtok (NULL, ", ")) {
		if (!strcmp (tok, "call")) {
			ops |= TAPE_CALL;
		} else if (!strcmp (tok, "file")) {
			ops |= TAPE_FILE;
		} else if (!strcmp (tok, "accept")) {
			ops |= TAPE_ACCEPT;
		} else if (!strcmp (tok, "all")) {
			ops |= TAPE_CALL | TAPE_FILE | TAPE_ACCEPT;
		} else {
			ops = 0;
			break;
		}
	}
	free (copy);
	return ops;
}

/* COBUL_TAPE_OPS: which kinds of operation are on the tape */
static void
tape_set_ops (const char *s)
{
	tape.ops = ops_of (s);
	if (!tape.ops) {
		fprintf (stderr, "cobul: COBUL_TAPE_OPS: %s is not made of "
			 "call, file, accept, all\n", s);
		exit (COBUL_EXIT_TAPE);
	}
}

static void
tape_set_calls (const char *s)
{
	char	*copy = xstrdup (s);
	char	*tok;

	for (tok = strtok (copy, ", "); tok; tok = strtok (NULL, ", ")) {
		tape.calls = xrealloc (tape.calls,
				sizeof (char *) * (size_t)(tape.ncalls + 1));
		tape.calls[tape.ncalls++] = xstrdup (tok);
	}
	free (copy);
}

/* The tape cannot give the result of the operation that is waiting
   (b describes it, as an external_pending stop does): the run ends. */
static void
tape_stop (const struct sb *b, const char *how, const char *why)
{
	struct sb	d = { NULL, 0, 0 };

	fflush (stdout);
	if (!b) {
		/* the entry values */
		fprintf (stderr, "cobul: tape, entry values: %s\n", why);
		sb_put (&d, "\"entry\":0,\"reason\":");
		sb_json_str (&d, why);
	} else {
		fprintf (stderr, "cobul: tape entry %d: %s\n", tape.pos + 1, why);
		fprintf (stderr, "cobul: waiting: %s}\n", b->s);
		sb_printf (&d, "\"entry\":%d,\"reason\":", tape.pos + 1);
		sb_json_str (&d, why);
		sb_put (&d, ",\"pending\":");
		sb_put (&d, b->s);
		sb_putc (&d, '}');
	}
	fflush (stderr);
	end_detail = d.s;
	cobul_end_run (COBUL_EXIT_TAPE, how);
}

/* Is an entry of "answers" for this operation?  It says what it is for
   as far as it knows. */
static int
answers_this (const struct jv *e, const struct act *a, const char *opname,
	      const unsigned int op, const char *name, const char *stmt)
{
	const struct jv	*line = j_get (e, "line");
	const char	*s = j_str (e, "op");

	if (s && strcmp (s, opname)) {
		return 0;
	}
	if (line && line->t == J_NUM
	 && (unsigned int)atol (line->s) != COB_GET_LINE_NUM (a->p->stmt)) {
		return 0;
	}
	if (op == TAPE_CALL) {
		s = j_str (e, "name");
		return !s || !strcmp (s, name);
	}
	if (op == TAPE_FILE) {
		s = j_str (e, "file");
		if (s && !name_eq (s, name)) {
			return 0;
		}
		s = j_str (e, "stmt");
		return !s || name_eq (s, stmt);
	}
	return 1;
}

/* "answers": the stand-in for a CALL by what its first argument says */
static struct jv *
answer_by_text (const struct act *a, const char *name)
{
	const cob_field	*f = a->call_nargs > 0 ? a->call_fields[0] : NULL;
	struct jv	*found = NULL;
	char		*text;
	int		i;

	if (!tape.by_text || !tape.by_text->n || !f || !f->data) {
		return NULL;
	}
	text = xmalloc (f->size + 1);
	memcpy (text, f->data, f->size);
	text[f->size] = 0;
	for (i = 0; i < tape.by_text->n && !found; i++) {
		const struct jv	*x = tape.by_text->items[i];
		if (!strcmp (j_str (x, "name"), name)
		 && glob_match (j_str (x, "text"), text)) {
			found = jv_copy (j_get (x, "result"));
		}
	}
	free (text);
	return found;
}

/* the member of an object of items ({"NAME": ..., "#12": ...}) that is
   for the item `ref` names, however each names it; NULL when none is */
static const struct jv *
same_item (const struct jv *obj, const char *ref)
{
	const struct jv	*v = j_get (obj, ref);
	struct fref	a, b;
	int		i;

	if (v || resolve_ref (ref, NULL, &a) || a.cond >= 0) {
		return v;
	}
	for (i = 0; i < obj->n; i++) {
		if (!resolve_ref (obj->keys[i], NULL, &b) && b.cond < 0
		 && b.p == a.p && b.idx == a.idx && b.nsubs == a.nsubs
		 && !memcmp (b.subs, a.subs, sizeof (int) * (size_t)a.nsubs)) {
			return obj->items[i];
		}
	}
	return NULL;
}

/* what a rule gave the file statement under way, for its event:
   ,"ruled":{...} */
static char	*ruled_json = NULL;

/* "answers" rules (see cmd_answers): the result of a file statement
   with the items a rule names given what other items hold now.  e: the
   entry for the statement, or NULL when there is none (it is freed when
   another result is made).  NULL: no rule gives a result. */
static struct jv *
with_rules (struct jv *e, const char *name, const char *stmt)
{
	const struct jv	*rule = NULL, *rf, *ef;
	const char	*st = e ? j_str (e, "status") : NULL;
	struct sb	b = { NULL, 0, 0 };
	struct sb	r = { NULL, 0, 0 };
	struct jv	*out;
	int		i, n = 0, nr = 0;

	for (i = 0; tape.rules && i < tape.rules->n && !rule; i++) {
		const struct jv	*x = tape.rules->items[i];
		const char	*s = j_str (x, "stmt");

		if (name_eq (j_str (x, "file"), name) && (!s || name_eq (s, stmt))) {
			rule = x;
		}
	}
	if (!rule || (st && st[0] != '0') || (e && j_bool (e, "free"))) {
		/* (none; or the entry says no success, or that it is to be
		   given as it is) */
		return e;
	}
	rf = j_get (rule, "fields");
	ef = e ? j_get (e, "fields") : NULL;
	if (ef && ef->t != J_OBJ) {
		ef = NULL;
	}
	sb_putc (&b, '{');
	for (i = 0; e && i < e->n; i++) {
		if (strcmp (e->keys[i], "fields")) {
			sb_printf (&b, "%s", n++ ? "," : "");
			sb_json_str (&b, e->keys[i]);
			sb_putc (&b, ':');
			sb_jv (&b, e->items[i]);
		}
	}
	if (!st) {
		sb_printf (&b, "%s\"status\":\"00\"", n++ ? "," : "");
	}
	sb_printf (&b, "%s\"fields\":{", n ? "," : "");
	n = 0;
	/* what the entry says, but the items a rule gives a value */
	for (i = 0; ef && i < ef->n; i++) {
		const struct jv	*v = same_item (rf, ef->keys[i]);

		if (v && v->t == J_OBJ && j_str (v, "same")) {
			continue;
		}
		sb_printf (&b, "%s", n++ ? "," : "");
		sb_json_str (&b, ef->keys[i]);
		sb_putc (&b, ':');
		sb_jv (&b, ef->items[i]);
	}
	sb_putc (&r, '{');
	for (i = 0; i < rf->n; i++) {
		const struct jv	*v = rf->items[i];
		const char	*same = v->t == J_OBJ ? j_str (v, "same") : NULL;
		const struct jv	*have = ef ? same_item (ef, rf->keys[i]) : NULL;
		const struct jv	*jat, *jlen;
		struct fref	to, from;
		cob_field	ft, ff;
		unsigned char	*buf;
		size_t		at, len, k;

		if (!same) {
			/* a value for an item the entry says nothing of */
			if (!have) {
				sb_printf (&b, "%s", n++ ? "," : "");
				sb_json_str (&b, rf->keys[i]);
				sb_putc (&b, ':');
				sb_jv (&b, v);
				sb_printf (&r, "%s", nr++ ? "," : "");
				sb_json_str (&r, rf->keys[i]);
				sb_putc (&r, ':');
				sb_jv (&r, v);
			}
			continue;
		}
		if (resolve_ref (rf->keys[i], NULL, &to)
		 || resolve_ref (same, NULL, &from)
		 || to.cond >= 0 || from.cond >= 0
		 || rt_of (to.p)->ndims[to.idx] != to.nsubs
		 || rt_of (from.p)->ndims[from.idx] != from.nsubs) {
			continue;	/* (no such items: nothing is given) */
		}
		field_cob (to.p, to.idx, field_addr (to.p, to.idx, to.subs), &ft);
		field_cob (from.p, from.idx,
			   field_addr (from.p, from.idx, from.subs), &ff);
		if (!ft.data || !ff.data) {
			continue;
		}
		/* the item as the entry has it (else empty), and in it, at
		   "at" for "len" bytes, what the other item holds now
		   (spaces after a shorter one) */
		buf = xmalloc (ft.size + 1);
		memset (buf, 0, ft.size);
		if (have && have->t == J_OBJ && j_str (have, "hex")) {
			size_t		hn = 0;
			unsigned char	*hb = hex_bytes (j_str (have, "hex"), &hn);

			if (hb) {
				memcpy (buf, hb, hn < ft.size ? hn : ft.size);
				free (hb);
			}
		}
		jat = j_get (v, "at");
		jlen = j_get (v, "len");
		at = jat && jat->t == J_NUM && atol (jat->s) > 0
		   ? (size_t)atol (jat->s) : 0;
		if (at >= ft.size) {
			free (buf);
			continue;
		}
		len = jlen && jlen->t == J_NUM && atol (jlen->s) > 0
		    ? (size_t)atol (jlen->s) : ft.size - at;
		if (len > ft.size - at) {
			len = ft.size - at;
		}
		for (k = 0; k < len; k++) {
			buf[at + k] = k < ff.size ? ff.data[k] : ' ';
		}
		sb_printf (&b, "%s", n++ ? "," : "");
		sb_json_str (&b, rf->keys[i]);
		sb_put (&b, ":{\"hex\":");
		sb_hex (&b, buf, ft.size);
		sb_putc (&b, '}');
		sb_printf (&r, "%s", nr++ ? "," : "");
		sb_json_str (&r, rf->keys[i]);
		sb_put (&r, ":{\"hex\":");
		sb_hex (&r, buf, ft.size);
		sb_putc (&r, '}');
		free (buf);
	}
	sb_put (&b, "}}");
	sb_putc (&r, '}');
	out = j_parse (b.s);
	free (b.s);
	if (!out) {
		free (r.s);
		return e;
	}
	free (ruled_json);
	ruled_json = nr ? r.s : NULL;
	if (!nr) {
		free (r.s);
	}
	jv_free (e);
	return out;
}

/* The result of the external operation that b describes: the next
   entry of the tape when the tape is for it, otherwise what the
   controller supplies at a pending stop.  NULL: the operation is to
   happen.  name is the program called, the file, or the ACCEPT source. */
static struct jv *
ext_result (struct sb *b, struct act *a, const int pend,
	    const unsigned int op, const char *name, const char *stmt,
	    const int next)
{
	static char	msg[400];
	const char	*opname = op == TAPE_CALL ? "call"
				: op == TAPE_FILE ? "file" : "accept";

	if (tape.on && tape.lenient && tape_covers (op, name)) {
		/* "answers": the entry for this operation when it is for
		   it, otherwise the stand-in */
		struct jv	*e = tape.pos < tape.n ? tape.items[tape.pos] : NULL;

		if (e) {
			tape.items[tape.pos] = NULL;
		}
		tape.pos++;
		a->tape_no = tape.pos;
		if (op == TAPE_CALL) {
			int	i;
			for (i = 0; i < tape.nends; i++) {
				if (!strcmp (tape.ends[i], name)) {
					jv_free (e);
					return j_parse ("{\"stop\":true}");
				}
			}
		}
		if (e && answers_this (e, a, opname, op, name, stmt)) {
			if (op == TAPE_FILE && tape.rules) {
				/* (a rule may give it its status too) */
				e = with_rules (e, name, stmt);
			}
			if (!check_supply (e, pend)) {
				return e;
			}
		}
		jv_free (e);
		if (op == TAPE_FILE) {
			if (tape.rules) {
				e = with_rules (NULL, name, stmt);
				if (e && !check_supply (e, pend)) {
					return e;
				}
				jv_free (e);
			}
			return j_parse (next ? "{\"status\":\"10\"}"
					: "{\"status\":\"00\"}");
		}
		if (op == TAPE_ACCEPT) {
			return NULL;		/* a real one */
		}
		e = answer_by_text (a, name);
		if (!e) {
			e = j_parse (tape.otherwise ? tape.otherwise : "{}");
		}
		if (e && !check_supply (e, pend)) {
			return e;
		}
		jv_free (e);
		return j_parse ("{}");
	}
	if (tape.on && tape_covers (op, name)) {
		if (tape.pos < tape.n) {
			struct jv	*e = tape.items[tape.pos];
			const char	*s = j_str (e, "op");
			const char	*err = NULL;

			if (s && strcmp (s, opname)) {
				snprintf (msg, sizeof (msg), "is the result of "
					  "a %s, but the program does a %s", s, opname);
				err = msg;
			} else if (op == TAPE_CALL) {
				s = j_str (e, "name");
				if (s && strcmp (s, name)) {
					snprintf (msg, sizeof (msg), "is the result "
						  "of a CALL of %s, but the program "
						  "calls %s", s, name);
					err = msg;
				}
			} else if (op == TAPE_FILE) {
				s = j_str (e, "file");
				if (s && !name_eq (s, name)) {
					snprintf (msg, sizeof (msg), "is for file "
						  "%s, but the program uses %s", s, name);
					err = msg;
				}
				s = j_str (e, "stmt");
				if (!err && s && !name_eq (s, stmt)) {
					snprintf (msg, sizeof (msg), "is the result "
						  "of a %s, but the program does a %s",
						  s, stmt);
					err = msg;
				}
			} else {
				s = j_str (e, "source");
				if (s && !name_eq (s, name)) {
					snprintf (msg, sizeof (msg), "is an ACCEPT "
						  "FROM %s, but the program accepts "
						  "from %s", s, name);
					err = msg;
				}
			}
			if (!err) {
				err = check_supply (e, pend);
			}
			if (err) {
				tape_stop (b, "tape_mismatch", err);
			}
			tape.items[tape.pos++] = NULL;
			a->tape_no = tape.pos;
			return e;
		}
		if (!pending_wanted ()) {
			snprintf (msg, sizeof (msg), "the tape has %d entr%s and "
				  "the program needs another", tape.n,
				  tape.n == 1 ? "y" : "ies");
			tape_stop (b, "tape_end", msg);
		}
	}
	if (pending_wanted ()) {
		return pending_stop (b, a, pend);
	}
	return NULL;
}

/* A supplied result is being applied: keep what the tape written from
   this run has to repeat besides the operation's own result. */
static void
ext_supplied (struct act *a, const struct jv *sup)
{
	const struct jv	*fields = j_get (sup, "fields");
	const struct jv	*prog = j_get (sup, "prog");

	a->supplied = 1;
	free (a->sup_fields);
	a->sup_fields = NULL;
	if (tape.out && (fields || j_bool (sup, "stop"))) {
		struct sb	b = { NULL, 0, 0 };
		if (fields) {
			sb_put (&b, ",\"fields\":");
			sb_jv (&b, fields);
		}
		if (fields && prog) {
			sb_put (&b, ",\"prog\":");
			sb_jv (&b, prog);
		}
		if (j_bool (sup, "stop")) {
			sb_put (&b, ",\"stop\":true");
		}
		a->sup_fields = b.s;
	}
}

/* ,"supplied":true[,"tape":N] of the event of a supplied operation */
static void
ev_supplied (struct sb *b, struct act *a)
{
	if (a->supplied) {
		a->supplied = 0;
		sb_put (b, ",\"supplied\":true");
		if (a->tape_no) {
			sb_printf (b, ",\"tape\":%d", a->tape_no);
		}
	}
	a->tape_no = 0;
}

/* Is the operation that has just finished to be written to the tape?
   Not what happens inside a real CALL that is itself on the tape: a run
   from the tape does not make that CALL, so it never gets there. */
static int
tape_records (const unsigned int op, const char *name)
{
	return tape.out && !tape.inside && tape_covers (op, name);
}

/* {"op":"..."  of an entry being recorded */
static void
tape_entry_begin (struct sb *b, const char *op)
{
	b->n = 0;
	sb_printf (b, "{\"op\":\"%s\"", op);
}

static void
tape_entry_end (struct sb *b, struct act *a)
{
	if (a->sup_fields) {
		sb_put (b, a->sup_fields);
		free (a->sup_fields);
		a->sup_fields = NULL;
	}
	sb_put (b, "}\n");
	tape_entry_flush ();
	fputs (b->s, tape.out);
	fflush (tape.out);
}

/* the value of an item as it reads and its exact bytes; null for an
   item that is not the program's to have changed */
static void
tape_value (struct sb *b, cob_field *f)
{
	if (!f || !f->data || (f->attr->flags & COB_FLAG_CONSTANT)) {
		sb_put (b, "null");
		return;
	}
	sb_putc (b, '{');
	fmt_value_member (b, f, 1);
	sb_putc (b, '}');
}

/* In a copy a real file operation would disturb the original run, which
   shares the open files: the copy ends instead. */
static void
copy_blocked_io (void)
{
	while (nacts) {
		struct act *a = top_act ();
		emit_prog_exit (a, HOW_BLOCKED_IO, return_code_of (a->p));
		act_pop ();
	}
	copy_exit (0);
}

/* Before a file statement.  Returns 1 when the operation must not
   really be done because the controller supplied its result: the file
   status and, for a READ, the record. */
int
cob_cobul_file_pre (cob_cobul_prog *p, cob_file *f, const int kind,
		    cob_field *fnstatus)
{
	struct act	*a = find_act (p);
	const int	next = kind == COB_COBUL_OP_READ_NEXT;
	const int	op = next ? COB_COBUL_OP_READ : kind;

	if (g.dead || !a || !f) {
		return 0;
	}
	if (ext_asked (TAPE_FILE, f->select_name)) {
		struct sb	b = { NULL, 0, 0 };
		struct jv	*sup;

		pending_begin (&b, a, "file");
		sb_put (&b, ",\"file\":");
		sb_json_str (&b, f->select_name);
		sb_printf (&b, ",\"stmt\":\"%s\"%s", file_ops[op],
			   next ? ",\"next\":true" : "");
		sup = ext_result (&b, a, PEND_FILE, TAPE_FILE, f->select_name,
				  file_ops[op], next);
		sb_free (&b);
		if (sup) {
			unsigned char	status[2] = { '0', '0' };
			size_t		len = 0;
			unsigned char	*rec = supplied_bytes (j_get (sup, "record"), &len);

			(void)supplied_status (sup, status);
			if (op == COB_COBUL_OP_READ && status[0] == '0'
			 && rec && f->record && f->record->data) {
				if (len > f->record_max) {
					len = f->record_max;
				}
				memcpy (f->record->data, rec, len);
				memset (f->record->data + len, ' ', f->record_max - len);
				if (f->organization == COB_ORG_LINE_SEQUENTIAL
				 || f->record_min != f->record_max) {
					f->record->size = len;
				} else {
					f->record->size = f->record_max;
				}
				if (f->variable_record) {
					cob_set_int (f->variable_record,
						     (int)f->record->size);
				}
				f->flag_read_done = 1;
			}
			free (rec);
			(void)supply_fields (sup, 0);
			cob_cobul_save_status (f, fnstatus, (status[0] - '0') * 10
				+ (isdigit (status[1]) ? status[1] - '0' : 0));
			if (!isdigit (status[1])) {
				f->file_status[1] = status[1];
				if (fnstatus) {
					fnstatus->data[1] = status[1];
				}
			}
			ext_supplied (a, sup);
			jv_free (sup);
			g.supply = NULL;
			return 1;
		}
	}
	if (g.is_copy && !g.allow_io) {
		copy_blocked_io ();
	}
	return 0;
}

/* After a file statement.  record is the record written, when the
   statement writes one. */
void
cob_cobul_file (cob_cobul_prog *p, cob_file *f, const int kind,
		cob_field *record)
{
	const int	next = kind == COB_COBUL_OP_READ_NEXT;
	const int	op = next ? COB_COBUL_OP_READ : kind;
	struct act	*a = find_act (p);
	struct sb	b = { NULL, 0, 0 };

	if (g.dead || !a || !f) {
		return;
	}
	ev_begin (&b, "external", p);
	sb_put (&b, ",\"op\":\"file\"");
	ev_at (&b, a);
	sb_put (&b, ",\"file\":");
	sb_json_str (&b, f->select_name);
	sb_printf (&b, ",\"stmt\":\"%s\"%s,\"status\":", file_ops[op],
		   next ? ",\"next\":true" : "");
	if (f->file_status) {
		sb_json_bytes (&b, f->file_status, 2);
	} else {
		sb_put (&b, "null");
	}
	if (op == COB_COBUL_OP_READ) {
		if (f->file_status && f->file_status[0] == '0'
		 && f->record && f->record->data) {
			sb_put (&b, ",\"record\":");
			sb_json_bytes (&b, f->record->data, f->record->size);
		}
	} else if (op == COB_COBUL_OP_WRITE || op == COB_COBUL_OP_REWRITE) {
		if (!record) {
			record = f->record;
		}
		if (record && record->data) {
			sb_put (&b, ",\"record\":");
			sb_json_bytes (&b, record->data, record->size);
		}
	}
	if (tape_records (TAPE_FILE, f->select_name)) {
		struct sb	t = { NULL, 0, 0 };

		tape_entry_begin (&t, "file");
		sb_put (&t, ",\"file\":");
		sb_json_str (&t, f->select_name);
		sb_printf (&t, ",\"stmt\":\"%s\"", file_ops[op]);
		ev_at (&t, a);
		sb_put (&t, ",\"status\":");
		if (f->file_status) {
			sb_json_bytes (&t, f->file_status, 2);
		} else {
			sb_put (&t, "\"00\"");
		}
		if (op == COB_COBUL_OP_READ) {
			if (f->file_status && f->file_status[0] == '0'
			 && f->record && f->record->data) {
				sb_put (&t, ",\"record\":");
				sb_json_bytes (&t, f->record->data, f->record->size);
			}
		} else if ((op == COB_COBUL_OP_WRITE || op == COB_COBUL_OP_REWRITE)
			&& record && record->data) {
			sb_put (&t, ",\"written\":");
			sb_json_bytes (&t, record->data, record->size);
		}
		tape_entry_end (&t, a);
		sb_free (&t);
	}
	if (ruled_json) {
		/* (what a rule of "answers" gave this statement) */
		sb_put (&b, ",\"ruled\":");
		sb_put (&b, ruled_json);
		free (ruled_json);
		ruled_json = NULL;
	}
	ev_supplied (&b, a);
	ev_emit (&b, EV_EXTERNAL, K_NONE, NULL, (int)(a - acts) + 1, a->depth);
	sb_free (&b);
}

/* Before an ACCEPT.  Returns 1 when the controller supplied the value. */
int
cob_cobul_accept_pre (cob_cobul_prog *p, cob_field *f, const char *source)
{
	struct act	*a = find_act (p);
	struct sb	b = { NULL, 0, 0 };
	struct jv	*sup;

	if (g.dead || !a || !f || !ext_asked (TAPE_ACCEPT, source)) {
		return 0;
	}
	pending_begin (&b, a, "accept");
	sb_put (&b, ",\"source\":");
	sb_json_str (&b, source);
	sb_put (&b, ",\"field\":");
	sb_field_at (&b, p, f);
	sup = ext_result (&b, a, PEND_ACCEPT, TAPE_ACCEPT, source, NULL, 0);
	sb_free (&b);
	if (!sup) {
		return 0;
	}
	if (j_get (sup, "value") || j_get (sup, "hex")) {
		supplied_value (f, sup);
	}
	(void)supply_fields (sup, 0);
	ext_supplied (a, sup);
	jv_free (sup);
	g.supply = NULL;
	return 1;
}

/* After an ACCEPT */
void
cob_cobul_accept (cob_cobul_prog *p, cob_field *f, const char *source)
{
	struct act	*a = find_act (p);
	struct sb	b = { NULL, 0, 0 };
	size_t		at;

	if (g.dead || !a) {
		return;
	}
	ev_begin (&b, "external", p);
	sb_put (&b, ",\"op\":\"accept\"");
	ev_at (&b, a);
	sb_put (&b, ",\"source\":");
	sb_json_str (&b, source);
	sb_putc (&b, ',');
	if (f) {
		sb_put (&b, "\"field\":");
		sb_field_at (&b, p, f);
		sb_putc (&b, ',');
		/* what is no value is told byte by byte */
		at = b.n;
		fmt_value_member (&b, f, 0);
		if (strstr (b.s + at, ",\"valid\":false")) {
			b.n = at;
			fmt_value_member (&b, f, 1);
		}
	} else {
		sb_put (&b, "\"value\":null");
	}
	if (f && tape_records (TAPE_ACCEPT, source)) {
		struct sb	t = { NULL, 0, 0 };

		tape_entry_begin (&t, "accept");
		sb_put (&t, ",\"source\":");
		sb_json_str (&t, source);
		ev_at (&t, a);
		sb_putc (&t, ',');
		fmt_value_member (&t, f, 1);
		tape_entry_end (&t, a);
		sb_free (&t);
	}
	ev_supplied (&b, a);
	ev_emit (&b, EV_EXTERNAL, K_NONE, NULL, (int)(a - acts) + 1, a->depth);
	sb_free (&b);
}

static void
call_clear (struct act *a)
{
	int	i;

	for (i = 0; i < a->call_nargs; i++) {
		free (a->call_before[i]);
	}
	free (a->call_before);
	free (a->call_fields);
	free (a->call_name);
	a->call_before = NULL;
	a->call_fields = NULL;
	a->call_name = NULL;
	a->call_nargs = 0;
	a->call_pending = 0;
	a->call_entered = 0;
}

/* Before a CALL: remember the arguments as they are now.  The name is
   a literal, or the content of a field.  flags: 1 when the CALL has ON
   EXCEPTION.  Returns 0 when the CALL is to happen, 1 when the
   controller supplied its result, 2 when it supplied a failure. */
int
cob_cobul_call_pre (cob_cobul_prog *p, const char *name, cob_field *name_field,
		    const int nargs, const int flags)
{
	struct act	*a = find_act (p);
	cob_global	*glob = cob_get_global_ptr ();
	cob_field	**params;
	int		i;

	if (g.dead || !a) {
		return 0;
	}
	call_clear (a);
	if (a->rec_real) {
		/* a CALL that never came back */
		a->rec_real = 0;
		tape.inside--;
	}
	if (name) {
		a->call_name = xstrdup (name);
	} else if (name_field && name_field->data) {
		size_t n = name_field->size;
		while (n && (name_field->data[n - 1] == ' '
			  || name_field->data[n - 1] == 0)) {
			n--;
		}
		a->call_name = xmalloc (n + 1);
		memcpy (a->call_name, name_field->data, n);
	} else {
		a->call_name = xstrdup ("");
	}
	a->call_stmt = p->stmt;
	a->call_pending = 1;
	params = glob && glob->cob_current_module
	       ? glob->cob_current_module->cob_procedure_params : NULL;
	if (params && nargs > 0) {
		a->call_nargs = nargs;
		a->call_fields = xmalloc (sizeof (cob_field *) * (size_t)nargs);
		a->call_before = xmalloc (sizeof (char *) * (size_t)nargs);
		for (i = 0; i < nargs; i++) {
			struct sb	v = { NULL, 0, 0 };
			a->call_fields[i] = params[i];
			if (params[i] && !arg_left_out (params[i])) {
				(void)fmt_value (&v, params[i]);
			} else {
				sb_put (&v, "null");
			}
			a->call_before[i] = v.s;
		}
	}
	if (ext_asked (TAPE_CALL, a->call_name)) {
		struct sb	b = { NULL, 0, 0 };
		struct jv	*sup;

		pending_begin (&b, a, "call");
		sb_put (&b, ",\"name\":");
		sb_json_str (&b, a->call_name);
		sb_put (&b, ",\"args\":[");
		for (i = 0; i < a->call_nargs; i++) {
			if (i) {
				sb_putc (&b, ',');
			}
			sb_put (&b, a->call_before[i]);
		}
		sb_put (&b, "],\"arg_fields\":[");
		for (i = 0; i < a->call_nargs; i++) {
			if (i) {
				sb_putc (&b, ',');
			}
			sb_field_at (&b, p, a->call_fields[i]);
		}
		sb_putc (&b, ']');
		sup = ext_result (&b, a,
				  (flags & 1) ? PEND_CALL_HANDLED : PEND_CALL,
				  TAPE_CALL, a->call_name, NULL, 0);
		sb_free (&b);
		if (sup) {
			const struct jv	*args = j_get (sup, "args");
			const struct jv	*rc = j_get (sup, "return_code");
			const int	failed = j_bool (sup, "exception");

			/* the arguments as they should be afterwards */
			for (i = 0; args && i < args->n && i < a->call_nargs; i++) {
				const struct jv	*v = args->items[i];
				cob_field	*f = a->call_fields[i];

				/* a literal or BY VALUE argument is not the
				   program's to have changed */
				if (!f || !f->data
				 || (f->attr->flags & COB_FLAG_CONSTANT)) {
					continue;
				}
				supplied_value (f, v);
			}
			(void)supply_fields (sup, 0);
			a->supplied_rc = rc && rc->t == J_NUM ? atoi (rc->s) : 0;
			if (!failed && p->return_code >= 0) {
				unsigned char *addr = field_addr (p, p->return_code, NULL);
				if (addr) {
					memcpy (addr, &a->supplied_rc, sizeof (int));
				}
			}
			ext_supplied (a, sup);
			if (j_bool (sup, "stop")) {
				/* it does not come back: an abend routine */
				const int	st = rc && rc->t == J_NUM
						   ? a->supplied_rc : 1;
				jv_free (sup);
				g.supply = NULL;
				cob_cobul_call_post (p, 0);
				cob_cobul_stop_run (p, st);
				cob_stop_run (st);
			}
			jv_free (sup);
			g.supply = NULL;
			return failed ? 2 : 1;
		}
	}
	if (tape_records (TAPE_CALL, a->call_name)) {
		/* a real CALL: what it does inside is not recorded */
		a->rec_real = 1;
		tape.inside++;
	}
	return 0;
}

/* RETURNING value of a CALL whose result was supplied */
int
cob_cobul_call_rc (cob_cobul_prog *p)
{
	const struct act *a = find_act (p);
	return a ? a->supplied_rc : 0;
}

/* After a CALL.  No event when the program called was itself compiled
   with cobul: its prog_enter and prog_exit were reported instead. */
void
cob_cobul_call_post (cob_cobul_prog *p, const int failed)
{
	struct act	*a = find_act (p);
	struct sb	b = { NULL, 0, 0 };
	int		i;

	if (g.dead || !a || !a->call_pending) {
		return;
	}
	if (a->rec_real) {
		a->rec_real = 0;
		tape.inside--;
	}
	if (tape_records (TAPE_CALL, a->call_name)) {
		struct sb	t = { NULL, 0, 0 };

		tape_entry_begin (&t, "call");
		sb_put (&t, ",\"name\":");
		sb_json_str (&t, a->call_name);
		ev_loc (&t, "at", p, a->cur_para, a->call_stmt);
		sb_put (&t, ",\"passed\":[");
		for (i = 0; i < a->call_nargs; i++) {
			if (i) {
				sb_putc (&t, ',');
			}
			sb_put (&t, a->call_before[i]);
		}
		sb_put (&t, "],\"args\":[");
		for (i = 0; i < a->call_nargs; i++) {
			if (i) {
				sb_putc (&t, ',');
			}
			tape_value (&t, a->call_fields[i]);
		}
		sb_printf (&t, "],\"return_code\":%d", return_code_of (p));
		if (failed) {
			sb_put (&t, ",\"exception\":true");
		}
		tape_entry_end (&t, a);
		sb_free (&t);
	}
	if (a->call_entered) {
		a->supplied = 0;
		a->tape_no = 0;
		call_clear (a);
		return;
	}
	ev_begin (&b, "external", p);
	sb_put (&b, ",\"op\":\"call\"");
	ev_loc (&b, "at", p, a->cur_para, a->call_stmt);
	sb_put (&b, ",\"name\":");
	sb_json_str (&b, a->call_name);
	sb_put (&b, ",\"args\":[");
	for (i = 0; i < a->call_nargs; i++) {
		if (i) {
			sb_putc (&b, ',');
		}
		sb_put (&b, "{\"before\":");
		sb_put (&b, a->call_before[i]);
		sb_put (&b, ",\"after\":");
		if (a->call_fields[i] && !arg_left_out (a->call_fields[i])) {
			(void)fmt_value (&b, a->call_fields[i]);
		} else {
			sb_put (&b, "null");
		}
		sb_putc (&b, '}');
	}
	/* which data items the arguments are, as the pending stop says */
	sb_put (&b, "],\"arg_fields\":[");
	for (i = 0; i < a->call_nargs; i++) {
		if (i) {
			sb_putc (&b, ',');
		}
		sb_field_at (&b, p, a->call_fields[i]);
	}
	sb_printf (&b, "],\"return_code\":%d", return_code_of (p));
	if (failed) {
		sb_put (&b, ",\"exception\":true");
	}
	ev_supplied (&b, a);
	call_clear (a);
	ev_emit (&b, EV_EXTERNAL, K_NONE, NULL, (int)(a - acts) + 1, a->depth);
	sb_free (&b);
}

/* ---------------------------------------------------------------- */
/* stage 4: decisions (-fcobul-decisions)                            */
/* ---------------------------------------------------------------- */

/* the parts of the condition being evaluated, as JSON */
/* (dec_parts, dec_nparts: see cmd_probe) */

static const char *
part_op_name (const char *op)
{
	static const struct {
		const char *func;
		const char *name;
	} tab[] = {
		{"cob_is_numeric", "NUMERIC"},
		{"cob_is_alpha", "ALPHABETIC"},
		{"cob_is_upper", "ALPHABETIC-UPPER"},
		{"cob_is_lower", "ALPHABETIC-LOWER"},
		{"cob_is_omitted", "OMITTED"},
		{NULL, NULL}
	};
	int	i;

	for (i = 0; tab[i].func; i++) {
		if (!strcmp (op, tab[i].func)) {
			return tab[i].name;
		}
	}
	return op;
}

/* One part of a condition has been evaluated: a comparison, or a test
   such as IS NUMERIC.  n numbers the parts of the condition from 1, in
   source order; left and right are the operands when they are data
   items or literals, left_id and right_id their indexes in the field
   table when they are data items (-1 otherwise).  Returns result. */
/* ,"key":"NAME(2,1)": the data item an operand is, with the
   subscripts worked out from where its bytes are */
static void
part_field_name (struct sb *b, const char *key, const cob_cobul_prog *p,
		 const int idx, const cob_field *f)
{
	const struct prog_rt	*rt = rt_of (p);
	const unsigned char	*first;
	int			subs[COBUL_MAX_DIMS];
	int			ones[COBUL_MAX_DIMS];
	long			off;
	int			i;

	if (!rt || idx < 0 || idx >= p->nfields || !f || !f->data) {
		return;
	}
	for (i = 0; i < COBUL_MAX_DIMS; i++) {
		ones[i] = 1;
	}
	first = field_addr (p, idx, ones);
	if (!first) {
		return;
	}
	off = (long)(f->data - first);
	for (i = 0; i < rt->ndims[idx]; i++) {
		const cob_cobul_field *d = &p->fields[rt->dims[idx][i]];
		if (off < 0 || d->size <= 0 || off / d->size >= d->occurs) {
			return;		/* not inside the table: leave it out */
		}
		subs[i] = (int)(off / d->size) + 1;
		off %= d->size;
	}
	if (off != 0) {
		return;
	}
	sb_printf (b, ",\"%s\":", key);
	sb_field_name (b, p, idx, subs, rt->ndims[idx]);
}

/* ,"left_from":"NAME"[,"left_at":[offset,length]]: the data item an
   operand was made from, when the operand is not the item itself but a
   part of it (then with the place, counted from 0) or a function of it.
   Of an element of a table only a part, with the subscripts worked out
   from where its bytes are: a function's bytes do not tell which one.
   The compiler gives -(index + 2) for that. */
static void
part_from_name (struct sb *b, const char *side, const cob_cobul_prog *p,
		const int code, const cob_field *f)
{
	const struct prog_rt	*rt = rt_of (p);
	const int		idx = -code - 2;
	const unsigned char	*item;

	if (!rt || idx < 0 || idx >= p->nfields) {
		return;
	}
	if (rt->ndims[idx]) {
		int	subs[COBUL_MAX_DIMS];
		int	ones[COBUL_MAX_DIMS];
		long	off;
		int	i;

		for (i = 0; i < COBUL_MAX_DIMS; i++) {
			ones[i] = 1;
		}
		item = field_addr (p, idx, ones);
		if (!item || !f || !f->data) {
			return;
		}
		off = (long)(f->data - item);
		for (i = 0; i < rt->ndims[idx]; i++) {
			const cob_cobul_field *d = &p->fields[rt->dims[idx][i]];
			if (off < 0 || d->size <= 0
			 || off / d->size >= d->occurs) {
				return;
			}
			subs[i] = (int)(off / d->size) + 1;
			off %= d->size;
		}
		if (off + (long)f->size > (long)p->fields[idx].size) {
			return;
		}
		sb_printf (b, ",\"%s_from\":", side);
		sb_field_name (b, p, idx, subs, rt->ndims[idx]);
		sb_printf (b, ",\"%s_at\":[%ld,%ld]", side, off, (long)f->size);
		return;
	}
	sb_printf (b, ",\"%s_from\":", side);
	sb_field_name (b, p, idx, NULL, 0);
	item = field_addr (p, idx, NULL);
	if (item && f->data >= item
	 && f->data + f->size <= item + p->fields[idx].size) {
		/* its bytes are the item's own: a part, not a function */
		sb_printf (b, ",\"%s_at\":[%ld,%ld]", side,
			   (long)(f->data - item), (long)f->size);
	}
}

int
cob_cobul_part (cob_cobul_prog *p, const int n, const char *op,
		const int result, cob_field *left, cob_field *right,
		const int left_id, const int right_id)
{
	if (!p->on || g.dead) {
		return result;
	}
	if (dec_nparts++) {
		sb_putc (&dec_parts, ',');
	}
	sb_printf (&dec_parts, "{\"n\":%d,\"op\":", n);
	sb_json_str (&dec_parts, part_op_name (op));
	sb_printf (&dec_parts, ",\"result\":%s", result ? "true" : "false");
	if (left) {
		sb_put (&dec_parts, ",\"left\":");
		(void)fmt_value (&dec_parts, left);
		part_field_name (&dec_parts, "left_field", p, left_id, left);
		part_from_name (&dec_parts, "left", p, left_id, left);
	}
	if (right) {
		sb_put (&dec_parts, ",\"right\":");
		(void)fmt_value (&dec_parts, right);
		part_field_name (&dec_parts, "right_field", p, right_id, right);
		part_from_name (&dec_parts, "right", p, right_id, right);
	}
	sb_putc (&dec_parts, '}');
	return result;
}

/* A condition has been evaluated.  id numbers the decision within the
   program (as in the field table file); kind is IF, WHEN, UNTIL, AT END
   and so on.  Returns outcome. */
int
cob_cobul_decision (cob_cobul_prog *p, const int id, const unsigned int stmt,
		    const char *kind, const int outcome)
{
	struct act	*a;
	struct sb	b = { NULL, 0, 0 };

	if (!p->on || g.dead) {
		return outcome;
	}
	if (trial.on) {
		/* (no event: the trial's line has what is asked for) */
		if (!trial.prog || !strcmp (trial.prog, p->prog_id)) {
			trial_decision (id, outcome);
		}
		dec_parts.n = 0;
		if (dec_parts.s) {
			dec_parts.s[0] = 0;
		}
		dec_nparts = 0;
		return outcome;
	}
	if (probing) {
		/* (no event: the probe's reply has it) */
		if (probe_nout++) {
			sb_putc (&probe_out, ',');
		}
		sb_printf (&probe_out, "{\"id\":%d,\"outcome\":%s", id,
			   outcome ? "true" : "false");
		if (dec_nparts && !probe_brief) {
			sb_put (&probe_out, ",\"parts\":[");
			sb_put (&probe_out, dec_parts.s);
			sb_putc (&probe_out, ']');
		}
		sb_putc (&probe_out, '}');
		dec_parts.n = 0;
		if (dec_parts.s) {
			dec_parts.s[0] = 0;
		}
		dec_nparts = 0;
		return outcome;
	}
	a = find_act (p);
	if (!a) {
		dec_parts.n = 0;
		dec_nparts = 0;
		return outcome;
	}
	ev_begin (&b, "decision", p);
	sb_printf (&b, ",\"id\":%d,\"stmt\":\"%s\"", id, kind);
	ev_loc (&b, "at", p, a->cur_para, stmt);
	sb_printf (&b, ",\"outcome\":%s", outcome ? "true" : "false");
	if (g.quiets || rt_of (p)->quiet_gen != g.quiet_gen) {
		struct prog_rt	*rt = rt_of (p);

		if (rt->quiet_gen != g.quiet_gen) {
			const struct quiet *q;
			rt->quiet = NULL;
			for (q = g.quiets; q; q = q->next) {
				if (!strcmp (q->prog, p->prog_id)) {
					rt->quiet = q;
				}
			}
			rt->quiet_gen = g.quiet_gen;
		}
		/* the trace file always has the whole event */
		if (rt->quiet && id >= 0 && id < rt->quiet->n
		 && rt->quiet->ids[id] && !g.trace) {
			dec_nparts = 0;
		}
	}
	if (dec_nparts) {
		sb_put (&b, ",\"parts\":[");
		sb_put (&b, dec_parts.s);
		sb_putc (&b, ']');
	}
	dec_parts.n = 0;
	if (dec_parts.s) {
		dec_parts.s[0] = 0;
	}
	dec_nparts = 0;
	ev_emit (&b, EV_DECISION, K_NONE, NULL, (int)(a - acts) + 1, a->depth);
	sb_free (&b);
	return outcome;
}

/* The end of a statement after which a probe begins (-fcobul-probes).
   An event, and so a stop, only when the controller asked for anchors
   (stops: events "anchor", anchors [n, ...]): otherwise nothing. */
void
cob_cobul_anchor (cob_cobul_prog *p, const int n)
{
	struct act	*a;
	struct sb	b = { NULL, 0, 0 };
	int		i;

	if (!p->on || g.dead || probing || g.fd < 0
	 || !(g.stop_mask & EV_ANCHOR)) {
		return;
	}
	if (nstop_anchors) {
		for (i = 0; i < nstop_anchors && stop_anchors[i] != n; i++) {
			;
		}
		if (i == nstop_anchors) {
			return;
		}
	}
	a = find_act (p);
	if (!a) {
		return;
	}
	ev_begin (&b, "anchor", p);
	sb_printf (&b, ",\"anchor\":%d", n);
	ev_loc (&b, "at", p, a->cur_para, p->stmt);
	ev_emit (&b, EV_ANCHOR, K_NONE, NULL, (int)(a - acts) + 1, a->depth);
	sb_free (&b);
}

/* A proxy (-fcobul-proxy) is where it takes its next unit: at its start,
   and each time a unit has returned.  how: 0 at the start, 1 returned,
   2 there is no such label.  The controller says what comes next ("unit");
   without a controller, or without that command, it is the program
   itself. */
void
cob_cobul_unit (cob_cobul_prog *p, const int how)
{
	static const char * const said[] = { "start", "returned", "unknown" };
	struct act	*a = find_act (p);
	struct sb	b = { NULL, 0, 0 };

	p->proxy = 1;
	p->unit = p->unit_thru = 0;
	if (g.dead || !a || g.fd < 0) {
		return;
	}
	a->depth = 0;
	a->pend = K_NONE;
	ev_begin (&b, "unit", p);
	sb_printf (&b, ",\"how\":\"%s\"", said[how]);
	ev_loc (&b, "at", p, a->cur_para, p->stmt);
	ev_emit (&b, EV_UNIT, K_NONE, NULL, (int)(a - acts) + 1, a->depth);
	sb_free (&b);
}

/* Makes the functions of the runtime (cob_move, cob_cmp, the intrinsic
   functions) usable by a process that runs no COBOL program: they look
   at the module that is running.  cobul/solve.py computes with them, so
   that a value it works out is the one the program would have. */
void
cob_cobul_calc (const int binary_truncate)
{
	static cob_module	*module = NULL;
	cob_global		*global = NULL;

	if (!module) {
		(void)cob_module_global_enter (&module, &global, 1, 0, NULL);
		module->module_name = "cobul-calc";
		module->module_formatted_date = "";
		module->module_source = "";
		module->decimal_point = '.';
		module->currency_symbol = '$';
		module->numeric_separator = ',';
		module->flag_pretty_display = 1;
	}
	module->flag_binary_truncate = (unsigned char)binary_truncate;
}
