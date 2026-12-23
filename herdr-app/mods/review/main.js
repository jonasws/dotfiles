// Opens Lumiere beside a sandboxed agent that asks for it. The agent cannot
// reach the hc socket (nono/profiles/liflig-base.json), so it asks with a status
// record in its own terminal; see request.js. The answer goes into a folder it
// can read and not write, so no link it plants there is followed.
//
// One copy floats in the layout and draws nothing (review-host in Rail.json).

import { View, div } from "gpui-kit";
import { exec, hc, terminals, panes, spaces, home, writeTextFile, notify, checking } from "herdr";
import { pending, placeOf, serve } from "./request.js";

export default class Review extends View {
  init(_props, cx) {
    if (checking()) return;
    this.seen = new Set();
    this.queue = [];
    this.busy = false;
    // terminals() reads what the app already holds, and nothing is redrawn.
    cx.timer.every(500, (cx) => {
      for (const req of pending(terminals(), this.seen, Date.now())) {
        this.seen.add(req.key);
        this.queue.push(req);
      }
      if (this.queue.length && !this.busy) {
        this.busy = true;
        cx.spawn(async (cx) => {
          try {
            while (this.queue.length) await this.answer(this.queue.shift(), cx);
          } finally {
            this.busy = false;
          }
        });
      }
    });
  }

  async answer(req, cx) {
    const viewer = `${home()}/dotfiles/herdr-app/scripts/review-viewer`;
    const place = (agent) => placeOf(agent, panes(), spaces());
    let reply;
    try {
      reply = await serve(req, { exec, hc, viewer, place });
    } catch (e) {
      reply = `refused ${String(e?.message ?? e).split("\n")[0]}`;
    }
    if (reply.startsWith("refused")) notify({ title: `Review for ${req.agent} did not open`, body: reply.slice(8), level: "warning" });
    const dir = `${home()}/.local/state/herdr-review`;
    const file = `${dir}/${req.key}`;
    await exec("mkdir", ["-p", "-m", "700", dir]);
    await writeTextFile(file, `${reply}\n`, null);
    cx.spawn(async (cx) => {
      await cx.sleep(30000);
      await exec("rm", ["-f", file]);
    });
  }

  render() {
    return div();
  }
}
