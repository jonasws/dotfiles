/**
 * One-row footer in the spirit of starship/claude.toml, drawn with the active
 * theme's colours (accent is Catppuccin mauve):
 *
 *   dotfiles  main                       sonnet-5-5 · med · 23% · $0.41
 */
import { basename } from "node:path";
import type { AssistantMessage } from "@earendil-works/pi-ai";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { truncateToWidth, visibleWidth } from "@earendil-works/pi-tui";

export default function (pi: ExtensionAPI) {
	pi.on("session_start", async (_event, ctx) => {
		if (!ctx.hasUI) return;
		ctx.ui.setFooter((tui, theme, footerData) => {
			const unsub = footerData.onBranchChange(() => tui.requestRender());
			return {
				dispose: unsub,
				invalidate() {},
				render(width: number): string[] {
					let cost = 0;
					for (const e of ctx.sessionManager.getBranch()) {
						if (e.type === "message" && e.message.role === "assistant") {
							cost += (e.message as AssistantMessage).usage.cost.total;
						}
					}
					const branch = footerData.getGitBranch();
					const left =
						theme.fg("accent", basename(ctx.cwd)) +
						(branch ? theme.fg("success", `  ${branch}`) : "");

					const model = (ctx.model?.id ?? "no model").replace(/^claude-/, "");
					const pct = ctx.getContextUsage()?.percent;
					const parts = [model, pi.getThinkingLevel()];
					if (pct != null) parts.push(`${Math.round(pct)}%`);
					parts.push(`$${cost.toFixed(2)}`);
					const right = theme.fg("dim", parts.join(" · "));

					const gap = " ".repeat(Math.max(1, width - visibleWidth(left) - visibleWidth(right)));
					return [truncateToWidth(left + gap + right, width)];
				},
			};
		});
	});
}
