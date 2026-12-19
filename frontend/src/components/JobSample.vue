<template>
  <details class="job-sample">
    <summary>{{ $t('home.jobs.title') }}</summary>
    <p>{{ $t('home.jobs.notice') }}</p>
    <form @submit.prevent="preview">
      <label>{{ $t('home.jobs.keywords') }}
        <input v-model="keywords" required maxlength="100" :disabled="busy || disabled" @input="reset" />
      </label>
      <label>{{ $t('home.jobs.location') }}
        <input v-model="location" required maxlength="100" :disabled="busy || disabled" @input="reset" />
      </label>
      <button :disabled="disabled || busy || !keywords.trim() || !location.trim()">
        {{ $t(busy ? 'home.jobs.loading' : 'home.jobs.preview') }}
      </button>
    </form>
    <p v-if="message" role="status">{{ $t(message) }}</p>
    <template v-if="sample?.count">
      <pre tabindex="0">{{ sample.text }}</pre>
      <p v-if="sample.capped">
        {{ $t('home.jobs.capped') }}
        <a :href="sample.report" target="_blank" rel="noopener noreferrer">{{ $t('home.jobs.report') }}</a>
      </p>
      <button type="button" :disabled="disabled" @click="attach">
        {{ $t('home.jobs.attach', { count: sample.count }) }}
      </button>
    </template>
  </details>
</template>

<script setup>
import { ref, onUnmounted } from 'vue'
import { previewJobs } from '../api/jobSample.js'

defineProps({ disabled: Boolean })
const emit = defineEmits(['attach'])
const keywords = ref('')
const location = ref('')
const busy = ref(false)
const sample = ref(null)
const message = ref('')
let controller

const reset = () => {
  sample.value = null
  message.value = ''
}

async function preview() {
  if (busy.value) return
  busy.value = true
  reset()
  controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), 30000)
  try {
    sample.value = await previewJobs(keywords.value, location.value, controller.signal)
    if (!sample.value.count) message.value = 'home.jobs.empty'
  } catch {
    message.value = 'home.jobs.failed'
  } finally {
    clearTimeout(timeout)
    busy.value = false
  }
}

function attach() {
  emit('attach', [new File([sample.value.text], `public-jobs-${Date.now()}.txt`, { type: 'text/plain' })])
  reset()
  message.value = 'home.jobs.attached'
}

onUnmounted(() => controller?.abort())
</script>

<style scoped>
.job-sample { margin-top: 14px; font-size: .85rem; line-height: 1.5; }
summary { cursor: pointer; font-weight: 600; }
p { color: #555; margin: 8px 0; }
form { display: flex; align-items: end; gap: 8px; flex-wrap: wrap; }
label { flex: 1 1 120px; min-width: 0; }
input, button { font: inherit; border: 1px solid #ccc; padding: 7px 9px; }
input { display: block; width: 100%; box-sizing: border-box; }
button { background: #111; color: #fff; cursor: pointer; }
button:disabled { opacity: .55; cursor: default; }
pre { padding: 10px; margin: 10px 0; background: #fafafa; white-space: pre-wrap; overflow-wrap: anywhere; max-height: 240px; overflow: auto; }
a { color: inherit; text-decoration: underline; }
</style>
