import { api, h, me, setMe, setShowBest, setSpeed, showBest, speed, SPEEDS, pace as botPace, PACES, setPace } from "./dom.js";
import { levelPicker } from "./home.js";

export async function settingsView() {
  const [player, { players }] = await Promise.all([
    api(`player?name=${encodeURIComponent(me())}`),
    api("players"),
  ]);
  const name = h("input", { id: "name", value: me(), required: true, maxlength: 100, list: "known" });
  const level = levelPicker(player.levels, player.start_rating);
  const pace = h(
    "select",
    { id: "speed", onchange: () => setSpeed(pace.value) },
    Object.entries(SPEEDS).map(([key, [label]]) =>
      h("option", { value: key, selected: key === speed() }, label),
    ),
  );
  const thinking = h(
    "select",
    { id: "pace", onchange: () => setPace(thinking.value) },
    Object.entries(PACES).map(([key, [label]]) =>
      h("option", { value: key, selected: key === botPace() }, label),
    ),
  );
  const arrow = h("input", {
    type: "checkbox",
    checked: showBest(),
    onchange: () => setShowBest(arrow.checked),
  });
  const message = h("p", { class: "quiet", role: "status" });
  async function save(event) {
    event.preventDefault();
    const chosen = name.value.trim();
    if (!chosen) return;
    try {
      if (chosen === me()) {
        await api("player", { name: chosen, start_rating: Number(level.value) }, "PUT");
        message.textContent = "Saved.";
      } else {
        setMe(chosen);
        const known = await api(`player?name=${encodeURIComponent(chosen)}`);
        if (known.start_rating === null)
          await api("player", { name: chosen, start_rating: Number(level.value) }, "PUT");
        else level.replaceWith(levelPicker(known.levels, known.start_rating));
        message.textContent = `You are now playing as ${chosen}.`;
      }
    } catch (error) {
      message.textContent = error.message;
    }
  }
  return {
    element: h(
      "div",
      { class: "page settings" },
      h("h1", null, "Settings"),
      h(
        "form",
        { class: "card-form", onsubmit: save },
        h("h2", null, "You"),
        h("label", { for: "name" }, "Name"),
        name,
        h("datalist", { id: "known" }, players.map((p) => h("option", { value: p.name }))),
        h("p", { class: "quiet small" }, "Games and ratings are kept under this name. Enter another to switch player."),
        h("label", { for: "level" }, "Starting level"),
        level,
        h("p", { class: "quiet small" }, "Changing this recalculates your rating from your first game."),
        h("button", { class: "primary" }, "Save"),
        message,
      ),
      h(
        "section",
        { class: "card-form" },
        h("h2", null, "Playing"),
        h("label", { for: "pace" }, "Your opponent"),
        thinking,
      ),
      h(
        "section",
        { class: "card-form" },
        h("h2", null, "Reviewing games"),
        h("label", { for: "speed" }, "Playback speed"),
        pace,
        h("label", { class: "check" }, arrow, "Draw arrows for the best moves"),
      ),
    ),
  };
}
