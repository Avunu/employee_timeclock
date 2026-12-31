<!--
  Button.vue — Local extension of the frappe-ui Button.

  Applies Job Timeclock style defaults:
    • Thicker border on "outline" variant (border-2)
    • Bolder font weight (font-semibold)
    • Slightly larger minimum hit target on touch screens (min-h-[3rem])

  All frappe-ui Button props, slots, and events are passed through unchanged.
  Use this component exactly as you would <Button> from frappe-ui.
-->
<template>
	<FrappeButton v-bind="{ ...$attrs, ...props, size: frappeSize }" :class="localClasses">
		<template v-for="(_, name) in $slots" #[name]="slotData">
			<slot :name="name" v-bind="slotData ?? {}" />
		</template>
	</FrappeButton>
</template>

<script lang="ts" setup>
import { computed } from "vue";
import { Button as FrappeButton } from "frappe-ui";
import type { Component } from "vue";
import type { RouterLinkProps } from "vue-router";

// frappe-ui 1.x's ButtonProps, plus the kiosk's "2xl" size. frappe-ui 1.x has no size that large, so
// "2xl" renders as "lg" with the frappe-ui 0.1 "2xl" metrics added below.
interface ButtonProps {
	theme?: "gray" | "blue" | "green" | "red";
	size?: "xs" | "sm" | "md" | "lg" | "2xl";
	variant?: "solid" | "subtle" | "outline" | "ghost";
	label?: string;
	icon?: string | Component;
	iconLeft?: string | Component;
	iconRight?: string | Component;
	tooltip?: string;
	loading?: boolean;
	loadingText?: string;
	disabled?: boolean;
	route?: RouterLinkProps["to"];
	link?: string;
	type?: "button" | "submit" | "reset";
}

defineOptions({ name: "Button", inheritAttrs: false });

const props = defineProps<ButtonProps>();

const frappeSize = computed(() => (props.size === "2xl" ? "lg" : props.size));

const localClasses = computed(() => {
	const classes: string[] = ["font-semibold", "min-h-[3rem]", "px-6", "py-3"];

	if (props.variant === "outline") {
		classes.push("!border-2");
	}

	if (props.size === "2xl") {
		classes.push("!h-[3.25rem]", "!text-2xl", "!rounded-xl");
	}

	return classes;
});
</script>
