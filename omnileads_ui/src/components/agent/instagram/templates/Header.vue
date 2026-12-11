<template>
  <div class="card">
    <Toolbar class="mb-4">
      <template #start>
        <h2 class="font-bold">{{ $t('globals.quick_replies') }}</h2>
      </template>
      <template #end>
        <Button
          icon="pi pi-times"
          class="p-button-danger"
          @click="close()"
          v-tooltip.top="$t('globals.close')"
        />
      </template>
    </Toolbar>
  </div>
</template>

<script>
export default {
    methods: {
        close () {
            this.$emit('handleClearFiltersEvent');
            const event = new CustomEvent('onInstagramTemplatesEvent', {
                detail: {
                    templates: false,
                    conversationId: null
                }
            });
            window.parent.document.dispatchEvent(event);
        }
    }
};
</script>
