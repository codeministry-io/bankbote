// What the page draws for the icon reference of the server (bankbote/reconciliation/icons.py): the rules are here,
// without a dependency, so that they can be tested on their own (bankbote/tests/test_reconciliation_icon_view.py
// runs this file as it is).

// The colours the server chooses from; the styles of BrandIcon.vue know each of them.
export const PALETTE = ["blue", "green", "yellow", "orange", "red", "purple", "pink", "cyan"];

// The symbol for a reference that gives nothing to draw.
export const UNKNOWN_ICON = "building-2";

const NEUTRAL = { kind: "icon", name: UNKNOWN_ICON, text: "" };

// What is drawn: an image while it loads, and the initials once it did not; an icon by its name; initials. A
// reference without letters or a name is drawn as the neutral icon, never as an empty square.
export function face(icon, broken) {
	if (!icon) return NEUTRAL;
	const text = icon.text || "";
	if (icon.kind === "image" && !broken) return { kind: "image", name: "", text };
	if (icon.kind === "icon" && icon.name) return { kind: "icon", name: icon.name, text };
	return text ? { kind: "initials", name: "", text } : NEUTRAL;
}

// The class of the background colour; a value that is not of the palette is never put into a class.
export function colour_class(icon) {
	return `color-${icon && PALETTE.includes(icon.color) ? icon.color : PALETTE[0]}`;
}
