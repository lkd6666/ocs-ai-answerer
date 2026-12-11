<template>
  <div class="answer-content">
    <template v-for="(part, index) in parts" :key="index">
      <template v-if="part.type === 'image'">
        <img v-if="!failed.has(index)" :src="part.src" alt="题目图片"
          class="answer-image" loading="lazy" referrerpolicy="no-referrer" @error="failed.add(index)" />
        <span v-else class="image-unavailable">图片加载失败</span>
      </template>
      <span v-else>{{ part.text }}</span>
    </template>
    <span v-if="!parts.length">{{ fallback }}</span>
  </div>
</template>

<script setup>
import { ref, watch } from 'vue'

const props = defineProps({
  parts: { type: Array, required: true },
  fallback: { type: String, default: '' },
})
const failed = ref(new Set())
watch(() => props.parts, () => failed.value.clear())
</script>

<style scoped>
.answer-content { white-space: pre-wrap; overflow-wrap: anywhere; }
.answer-image { display: block; max-inline-size: 100%; max-block-size: min(55vh, 420px); object-fit: contain; margin: 7px 0; border-radius: var(--radius-control); }
.image-unavailable { display: block; color: var(--muted); margin: 4px 0; }
</style>
