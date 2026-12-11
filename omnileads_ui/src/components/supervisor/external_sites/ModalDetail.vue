<template>
  <Dialog
    :visible="showModal"
    :style="{ width: '30vw' }"
    :closable="false"
    :modal="false"
  >
    <template #header>
      <h2>{{ $t('views.external_sites_modal.detail_title') }}</h2>
    </template>
    <p>
      <b>{{ $t("models.external_site.name") }}: </b>
      {{ externalSite.nombre }}
    </p>
    <p>
      <b>{{ $t("models.external_site.url") }}: </b>
      {{ externalSite.url }}
    </p>
    <p>
      <b>{{ $t("models.external_site.method") }}: </b>
      {{ getMethod(externalSite.metodo) }}
    </p>
    <p>
      <b>{{ $t("models.external_site.trigger") }}: </b>
      {{ getTigger(externalSite.disparador) }}
    </p>
    <p>
      <b>{{ $t("models.external_site.format") }}: </b>
      {{ getFormat(externalSite.formato) }}
    </p>
    <p>
      <b>{{ $t("models.external_site.objective") }}: </b>
      {{ getObjective(externalSite.objetivo) }}
    </p>
    <p>
      <b>{{ $t("models.external_site.status") }}: </b>
      {{ getStatus(externalSite.oculto) }}
    </p>
    <p>
      <b>{{ $t("globals.external_site_authentication") }}: </b>
      {{ externalSite.autenticacion ? getAutenticacion(externalSite.autenticacion) : '-----' }}
    </p>
    <template #footer>
      <Button :label="$t('globals.close')" @click="closeModal" />
    </template>
  </Dialog>
</template>

<script>
import { mapActions, mapState } from 'vuex';
export default {
    props: {
        showModal: {
            type: Boolean,
            default: false
        },
        externalSite: {
            type: Object,
            default: function () {
                return {
                    name: '',
                    url: '',
                    disparador: 0,
                    metodo: 0,
                    objetivo: 0,
                    formato: 0
                };
            }
        }
    },
    computed: {
        ...mapState(['externalSiteAuthentication'])
    },
    methods: {
        ...mapActions(['initExternalSiteAuthentication']),
        closeModal () {
            this.$emit('handleModal', false);
        },
        getAutenticacion (id) {
            this.initExternalSiteAuthentication(id);
            return this.externalSiteAuthentication.nombre;
        },
        getMethod (option) {
            if (option === 1) {
                return 'GET';
            } else {
                return 'POST';
            }
        },
        getObjective (option) {
            if (option === 1) {
                return this.$t('forms.external_site.objectives.opt1');
            } else {
                return this.$t('forms.external_site.objectives.opt2');
            }
        },
        getStatus (option) {
            if (option) {
                return this.$tc('globals.inactive', 1);
            } else {
                return this.$tc('globals.active', 1);
            }
        },
        getTigger (option) {
            if (option === 1) {
                return this.$t('forms.external_site.triggers.opt1');
            } else if (option === 2) {
                return this.$t('forms.external_site.triggers.opt2');
            } else if (option === 3) {
                return this.$t('forms.external_site.triggers.opt3');
            } else if (option === 4) {
                return this.$t('forms.external_site.triggers.opt4');
            }
        },
        getFormat (option) {
            if (option === 1) {
                return 'Multipart / FormData';
            } else if (option === 2) {
                return 'WWW Form Urlencoded';
            } else if (option === 3) {
                return 'Texto Plano';
            } else if (option === 4) {
                return 'Json';
            }
        }
    }
};
</script>
