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
});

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
