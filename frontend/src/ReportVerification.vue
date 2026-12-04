<script setup lang="ts">
import type { ClaimLink, VerificationCheck } from './api'

defineProps<{ checks?:VerificationCheck[]; claims?:ClaimLink[] }>()
const emit = defineEmits<{ claim:[id:string]; source:[id:string] }>()
const labels = {direct:'直接通过', repaired:'修订后通过', removed:'未保留'}
</script>

<template>
  <details v-if="checks?.some(check => check.outcome)" class="technical-details">
    <summary>逐条结论核验</summary>
    <ul class="coverage-list">
      <template v-for="(check, row) in checks" :key="row">
        <li v-if="check.outcome">
          <strong>{{labels[check.outcome]}}</strong>
          <button v-if="check.claim_id" class="text-button" @click="emit('claim',check.claim_id)">
            {{claims?.find(claim => claim.id === check.claim_id)?.text || '核对这条结论'}}
          </button>
          <p v-if="check.reason">{{check.reason}}</p>
          <button v-for="id in check.source_ids" :key="id" class="text-button" @click="emit('source',id)">
            查看来源 {{id}}
          </button>
        </li>
      </template>
    </ul>
  </details>
</template>
