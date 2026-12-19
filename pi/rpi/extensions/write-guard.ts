/**
 * Write guard: blocks pi's write and edit tools outside the project, the git
 * root of the directory pi started in (or that directory outside a
 * repository), and the temporary directory.
 *
 * This is a guard against mistakes, with a clear message for the model. It is
 * not the boundary: bash can write anywhere it likes as far as pi is
 * concerned. fnox's sandbox (fnox.toml, launch) enforces the same limit on
 * every process, bash included.
 *
 * Based on pi's examples/extensions/protected-paths.ts.
 */

import { existsSync, realpathSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, isAbsolute, join, relative, resolve } from "node:path";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

/** The nearest directory at or above `dir` with a .git entry, or `dir`. */
function projectRoot(dir: string): string {
	for (let d = dir; ; d = dirname(d)) {
		if (existsSync(join(d, ".git"))) return d;
		if (dirname(d) === d) return dir;
	}
}

/** The real path of `p`, or of its nearest existing parent plus the rest. */
function real(p: string): string {
	let head = p;
	const tail: string[] = [];
	while (!existsSync(head) && dirname(head) !== head) {
		tail.unshift(head.slice(dirname(head).length + 1));
		head = dirname(head);
	}
	try {
		return join(realpathSync(head), ...tail);
	} catch {
		return p;
	}
}

const inside = (p: string, dir: string) => {
	const rel = relative(dir, p);
	return rel === "" || (!rel.startsWith("..") && !isAbsolute(rel));
};

export default function (pi: ExtensionAPI) {
	pi.on("tool_call", async (event, ctx) => {
		if (event.toolName !== "write" && event.toolName !== "edit") return undefined;

		const input = event.input as { path?: string; file_path?: string };
		const raw = input.path ?? input.file_path;
		if (typeof raw !== "string" || raw === "") return undefined;

		const expanded = raw === "~" || raw.startsWith("~/") ? join(process.env.HOME ?? "~", raw.slice(1)) : raw;
		const target = real(resolve(ctx.cwd, expanded));
		const root = real(projectRoot(ctx.cwd));
		const allowed = [root, real(tmpdir()), "/tmp"];
		if (allowed.some((dir) => inside(target, dir))) return undefined;

		const reason = `${event.toolName} outside the project is blocked: ${target} is not under ${root} or the temporary directory`;
		if (ctx.hasUI) ctx.ui.notify(reason, "warning");
		return { block: true, reason };
	});
}
