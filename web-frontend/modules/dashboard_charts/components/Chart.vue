<template>
  <div ref="container" class="chart">
    <template v-if="hasData">
      <Pie
        v-if="isPie"
        ref="chart"
        :data="data"
        :options="mergedOptions"
        :width="size.width"
        :height="size.height"
      />
      <Bar
        v-else
        ref="chart"
        :data="data"
        :options="mergedOptions"
        :width="size.width"
        :height="size.height"
      />
    </template>
    <div v-else class="chart__no-data">
      <div class="chart__no-data-line"></div>
      <div class="chart__no-data-line"></div>
      <div class="chart__no-data-line"></div>
      <div class="chart__no-data-text">{{ $t('chart.noData') }}</div>
    </div>
  </div>
</template>

<script setup>
/**
 * Draws a Chart.js chart. It is shared by the chart widgets of the dashboard and
 * by the graph element of the builder, so its contract is kept small: the Chart.js
 * `data` and `options` go in, `rendered` comes out.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import merge from 'lodash/merge'
import { Bar, Pie } from 'vue-chartjs'
import {
  ArcElement,
  BarController,
  BarElement,
  CategoryScale,
  Chart as ChartJS,
  DoughnutController,
  Legend,
  LineController,
  LineElement,
  LinearScale,
  PieController,
  PointElement,
  Title,
  Tooltip,
} from 'chart.js'
import {
  convertChartJsType,
  isPieType,
} from '@baserow/modules/dashboard_charts/utils/chart'

ChartJS.register(
  ArcElement,
  LineElement,
  BarElement,
  PointElement,
  BarController,
  DoughnutController,
  LineController,
  PieController,
  CategoryScale,
  LinearScale,
  Legend,
  Title,
  Tooltip
)

const MIN_LABEL_LENGTH = 4
const MAX_LABEL_LENGTH = 25

const props = defineProps({
  /** The Chart.js data object `{ labels, datasets }`. */
  data: {
    type: Object,
    required: false,
    default: () => ({ datasets: [] }),
  },
  /** The Chart.js options, deep merged over the defaults of the component. */
  options: {
    type: Object,
    required: false,
    default: () => ({}),
  },
})
const emit = defineEmits(['rendered'])

const container = ref(null)
const chart = ref(null)
const size = ref({ width: 300, height: 200 })
let observer = null

const hasData = computed(() => (props.data?.datasets || []).length > 0)
const isPie = computed(() =>
  isPieType(convertChartJsType(props.data?.datasets?.[0]?.type))
)

const truncateLabel = (label, width, count) => {
  const text = String(label ?? '')
  const available = Math.floor(width / Math.max(count, 1) / 7)
  const length = Math.min(
    MAX_LABEL_LENGTH,
    Math.max(MIN_LABEL_LENGTH, available)
  )
  return text.length > length ? `${text.slice(0, length - 1)}…` : text
}

const defaultOptions = computed(() => {
  const width = size.value.width
  const defaults = {
    responsive: false,
    maintainAspectRatio: false,
    animation: { duration: 250 },
    plugins: {
      legend: {
        position: 'bottom',
        align: 'start',
        labels: { usePointStyle: true, pointStyle: 'circle' },
      },
      tooltip: { backgroundColor: '#202128' },
    },
    elements: {
      bar: { borderRadius: { topLeft: 4, topRight: 4 } },
    },
    datasets: { bar: { backgroundColor: '#5190ef' } },
  }
  if (isPie.value) {
    // The legend names the slices, with the dataset when there are several.
    defaults.plugins.legend.labels.generateLabels = (chartInstance) => {
      const { labels, datasets } = chartInstance.data
      return (labels || []).flatMap((label, index) =>
        datasets.map((dataset, datasetIndex) => ({
          text:
            datasets.length > 1 && dataset.label
              ? `${label} - ${dataset.label}`
              : String(label),
          fillStyle: Array.isArray(dataset.backgroundColor)
            ? dataset.backgroundColor[index]
            : dataset.backgroundColor,
          strokeStyle: 'transparent',
          pointStyle: 'circle',
          hidden: !chartInstance.getDataVisibility(index),
          index,
          datasetIndex,
        }))
      )
    }
  } else {
    defaults.scales = {
      x: {
        ticks: {
          callback(value) {
            const label = this.getLabelForValue(value)
            return truncateLabel(label, width, this.ticks?.length || 1)
          },
        },
      },
      y: { beginAtZero: true },
    }
  }
  return defaults
})

const mergedOptions = computed(() =>
  merge({}, defaultOptions.value, props.options)
)

const emitRendered = async () => {
  await nextTick()
  requestAnimationFrame(() => emit('rendered'))
}

const updateSize = () => {
  if (!container.value) {
    return
  }
  const { clientWidth, clientHeight } = container.value
  if (clientWidth && clientHeight) {
    size.value = { width: clientWidth, height: clientHeight }
  }
}

onMounted(() => {
  updateSize()
  if (typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(() => {
      updateSize()
      chart.value?.chart?.resize(size.value.width, size.value.height)
    })
    observer.observe(container.value)
  }
  emitRendered()
})

onBeforeUnmount(() => {
  observer?.disconnect()
})

watch(() => props.data, emitRendered, { deep: true })
</script>
