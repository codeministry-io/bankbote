// The zoom of the document in the pane, without a dependency so that bankbote/tests/test_reconciliation_zoom.py
// runs this file as it is.
//
// A browser's PDF viewer reads its open parameters (view, zoom) from the address fragment only when it loads
// the document; a changed fragment of the same address is a same-document navigation that it ignores. So the
// address never carries the zoom: the viewer stays fitted to the width of its frame, and the frame is as wide
// as the zoom says. Both viewers refit the page when the frame is resized, which makes a wider frame a larger
// page without a reload and keeps the page the person is on.

export const ZOOM_MIN = 50;
export const ZOOM_MAX = 300;
export const ZOOM_STEP = 25;
export const ZOOM_RESET = 100;

// Chrome's viewer reads toolbar, navpanes and view, Firefox's reads zoom; each ignores what it does not know.
const FIT_WIDTH = "toolbar=0&navpanes=0&view=FitH&zoom=page-width";

export function stepped_zoom(current, step) {
	return Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, current + step));
}

export function viewer_url(url) {
	return `${url}#${FIT_WIDTH}`;
}

// Below 100 % the frame is narrower than its box and sits in the middle; above, it starts at the left edge,
// where the box scrolls to the rest.
export function frame_style(zoom) {
	return { width: `${zoom}%`, margin: zoom < ZOOM_RESET ? "0 auto" : "0" };
}
