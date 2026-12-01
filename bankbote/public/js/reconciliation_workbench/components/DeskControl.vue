<template>
	<div ref="host" class="bankbote-control"></div>
</template>

<script setup>
// One of the desk's own controls (Link, Select, Date, Data …) inside a component, made the way Frappe's
// builders make theirs, so it looks and behaves like every other field of the desk in both themes.
import { onMounted, ref, watch } from "vue";

const props = defineProps({
	df: { type: Object, required: true },
	modelValue: { type: [String, Number], default: "" },
});
const emit = defineEmits(["update:modelValue", "enter"]);

const host = ref(null);
let control = null;

function value_of() {
	const value = control.get_value();
	return value === null || value === undefined ? "" : value;
}

onMounted(() => {
	control = frappe.ui.form.make_control({
		parent: host.value,
		df: {
			...props.df,
			change: () => {
				if (value_of() !== (props.modelValue ?? "")) emit("update:modelValue", value_of());
			},
		},
		render_input: true,
		only_input: !props.df.label,
	});
	control.set_value(props.modelValue ?? "");
	control.$input?.on("keydown", (event) => {
		if (event.key === "Enter" && !event.shiftKey) emit("enter", value_of());
	});
	if (props.df.placeholder) control.$input?.attr("placeholder", props.df.placeholder);
	// A field without a label above it names itself, to the eye on hover and to assistive technology.
	if (!props.df.label && props.df.placeholder) {
		control.$input?.attr({ "aria-label": props.df.placeholder, title: props.df.placeholder });
	}
	if (control.awesomplete) overlay(control);
});

// The panes scroll, and a dropdown inside them would be cut off at their edge. While it is open the list of a
// Link is placed over the page at the field, as in a dialog, and follows it when the page scrolls.
function overlay(link) {
	const dropdown = link.awesomplete.ul;
	const place = () => {
		const box = link.$input.get(0).getBoundingClientRect();
		const below = window.innerHeight - box.bottom;
		Object.assign(dropdown.style, {
			position: "fixed",
			left: `${Math.max(8, Math.min(box.left, window.innerWidth - Math.max(box.width, 288) - 8))}px`,
			width: `${Math.max(box.width, 288)}px`,
			top: below > 240 ? `${box.bottom + 4}px` : "auto",
			bottom: below > 240 ? "auto" : `${window.innerHeight - box.top + 4}px`,
			right: "auto",
			zIndex: 1061,
		});
		dropdown.classList.remove("awesomplete-align-right");
	};
	link.$input.on("awesomplete-open", () => {
		place();
		window.addEventListener("scroll", place, true);
		window.addEventListener("resize", place);
	});
	link.$input.on("awesomplete-close", () => {
		window.removeEventListener("scroll", place, true);
		window.removeEventListener("resize", place);
	});
}

watch(
	() => props.modelValue,
	(value) => {
		if (control && value_of() !== (value ?? "")) control.set_value(value ?? "");
	}
);

watch(
	() => props.df.options,
	(options) => {
		if (!control || !Array.isArray(options)) return;
		control.df.options = options;
		control.set_options?.();
		control.set_value(props.modelValue ?? "");
	},
	{ deep: true }
);

defineExpose({
	focus: () => control?.$input?.trigger("focus"),
	value: () => (control ? value_of() : ""),
});
</script>

<style>
.bankbote-control .form-group,
.bankbote-control .frappe-control {
	margin-bottom: 0;
}
</style>
