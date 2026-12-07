// The tuios prefix layer. Ctrl+B opens this as a popup listing its keys; the
// next key runs its action and closes it. A copy with props {role: "host"}
// floats in the layout, draws nothing and takes the popups that a key in
// keys.json sends straight to it, such as "leader.lazygit".

import { View, div } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { props, run, theme, closeOverlay, openOverlay, focused, panes, nextCommand, checking } from "herdr";
import { openPopup, POPUPS } from "./popup.js";
import { BINDINGS, keyName } from "./bindings.js";

function newWorktree() {
  const f = focused();
  const folder = panes().find((p) => p.focused)?.cwd ?? f?.cwd;
  openOverlay({ mod: "worktree-beside", kind: "dialog", width: 460, height: 280, props: { space: f?.space, folder, action: "new" } });
}

export default class Leader extends View {
  init(_props, cx) {
    this.host = props()?.role === "host";
    if (this.host) {
      if (checking()) return;
      cx.spawn(async (cx) => {
        await cx.sleep(0);
        for (;;) {
          const c = await nextCommand();
          if (POPUPS[c]) await openPopup(c, cx);
        }
      });
      return;
    }
    this.handle = cx.focus_handle();
    this.handle.focus();
  }

  close() {
    const id = props()?.overlay;
    if (id) closeOverlay(id);
  }

  fire(b, cx) {
    this.close();
    if (b.popup) cx.spawn(async (cx) => { await cx.sleep(0); await openPopup(b.popup, cx); });
    else if (b.worktree) newWorktree();
    else run(b.cmd, b.args ?? {});
  }

  render() {
    if (this.host) return div();
    const t = theme();
    const groups = [...new Set(BINDINGS.map((b) => b.group))];
    return v_flex()
      .id("leader")
      .track_focus(this.handle)
      .size_full()
      .p(14)
      .gap(10)
      .bg(t.popover)
      .text_size(12)
      .on_key_down((e, cx) => {
        const k = keyName(e);
        if (k === "escape") return this.close();
        const b = BINDINGS.find((b) => b.key === k);
        if (!b) return;
        cx.stop_propagation();
        this.fire(b, cx);
      })
      .child(div().text_size(14).font_semibold().text_color(t.foreground).child("Ctrl+B"))
      .child(
        h_flex().gap(18).items_start().children(
          groups.map((g) =>
            v_flex().id(`g-${g}`).gap(3).children([
              div().text_color(t.dim).child(g),
              ...BINDINGS.filter((b) => b.group === g).map((b) =>
                h_flex().id(`k-${b.key}`).gap(8).cursor_pointer()
                  .hover((s) => s.bg(t.hover))
                  .on_click((_e, cx) => this.fire(b, cx))
                  .child(div().w(52).text_color(t.accent).child(b.key))
                  .child(div().text_color(t.foreground).child(b.label))),
            ])))
      );
  }
}
