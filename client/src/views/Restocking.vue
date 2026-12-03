<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <div v-if="confirmation" class="confirmation">
        <div class="confirmation-title">{{ t('restocking.confirmation.title') }}</div>
        <div class="confirmation-details">
          <span>{{ t('restocking.confirmation.orderNumber') }}: <strong>{{ confirmation.order_number }}</strong></span>
          <span>{{ t('restocking.confirmation.expectedDelivery') }}: <strong>{{ formatDate(confirmation.expected_delivery) }}</strong></span>
          <span>{{ t('restocking.confirmation.leadTime') }}: <strong>{{ t('restocking.confirmation.days', { count: confirmation.lead_time_days }) }}</strong></span>
        </div>
        <router-link to="/orders" class="confirmation-link">{{ t('restocking.confirmation.viewOrders') }}</router-link>
      </div>

      <div v-if="submitError" class="error submit-error">{{ submitError }}</div>

      <div v-if="maxBudget === 0" class="card empty-card">{{ t('restocking.noNeed') }}</div>
      <template v-else>
        <div class="card budget-card">
          <div class="budget-row">
            <label for="budget-slider" class="budget-label">{{ t('restocking.budget') }}</label>
            <span class="budget-value">{{ currencySymbol }}{{ budget.toLocaleString() }}</span>
          </div>
          <input
            id="budget-slider"
            v-model.number="budget"
            type="range"
            min="0"
            :max="maxBudget"
            :step="step"
            class="budget-slider"
          />
          <div class="budget-hint">{{ t('restocking.budgetHint', { max: currencySymbol + maxBudget.toLocaleString() }) }}</div>
        </div>

        <div class="summary-grid">
          <div class="summary-card">
            <div class="summary-label">{{ t('restocking.spent') }}</div>
            <div class="summary-value">{{ currencySymbol }}{{ formatMoney(totalSpent) }}</div>
          </div>
          <div class="summary-card">
            <div class="summary-label">{{ t('restocking.remaining') }}</div>
            <div class="summary-value">{{ currencySymbol }}{{ formatMoney(remainingBudget) }}</div>
          </div>
          <div class="summary-card">
            <div class="summary-label">{{ t('restocking.itemCount') }}</div>
            <div class="summary-value">{{ recommendations.length }}</div>
          </div>
        </div>

        <div class="card">
          <div class="card-header">
            <h3 class="card-title">{{ t('restocking.title') }} ({{ recommendations.length }})</h3>
            <button
              type="button"
              class="place-order-btn"
              :disabled="recommendations.length === 0 || submitting"
              @click="placeOrder"
            >
              {{ submitting ? t('restocking.submitting') : t('restocking.placeOrder') }}
            </button>
          </div>
          <div v-if="recommendations.length === 0" class="empty-message">{{ t('restocking.noRecommendations') }}</div>
          <div v-else class="table-container">
            <table>
              <thead>
                <tr>
                  <th>{{ t('restocking.table.sku') }}</th>
                  <th>{{ t('restocking.table.name') }}</th>
                  <th>{{ t('restocking.table.trend') }}</th>
                  <th class="num">{{ t('restocking.table.need') }}</th>
                  <th class="num">{{ t('restocking.table.quantity') }}</th>
                  <th class="num">{{ t('restocking.table.unitCost') }}</th>
                  <th class="num">{{ t('restocking.table.lineTotal') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="rec in recommendations" :key="rec.key">
                  <td><strong>{{ rec.sku }}</strong></td>
                  <td>{{ translateProductName(rec.name) }}</td>
                  <td>
                    <span :class="['badge', rec.trend]">{{ t(`trends.${rec.trend}`) }}</span>
                  </td>
                  <td class="num">{{ rec.need }}</td>
                  <td class="num"><strong>{{ rec.quantity }}</strong></td>
                  <td class="num">{{ currencySymbol }}{{ formatMoney(rec.unit_cost) }}</td>
                  <td class="num"><strong>{{ currencySymbol }}{{ formatMoney(rec.lineTotal) }}</strong></td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </template>
    </div>
  </div>
</template>

<script>
import { ref, computed, onMounted } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'

const TREND_RANK = { increasing: 0, stable: 1, decreasing: 2 }

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency, currentLocale, translateProductName } = useI18n()

    const currencySymbol = computed(() => (currentCurrency.value === 'JPY' ? '¥' : '$'))

    const loading = ref(true)
    const error = ref(null)
    const forecasts = ref([])
    const budget = ref(0)
    const submitting = ref(false)
    const submitError = ref(null)
    const confirmation = ref(null)

    // Items that need restocking, ranked by trend then need
    const needItems = computed(() => {
      return forecasts.value
        .map(f => ({
          key: `${f.item_sku}-${f.warehouse}`,
          sku: f.item_sku,
          name: f.item_name,
          trend: f.trend,
          need: Math.ceil((f.forecasted_demand || 0) - (f.quantity_on_hand || 0)),
          unit_cost: Number(f.unit_cost) || 0,
          warehouse: f.warehouse,
          category: f.category
        }))
        .filter(i => i.need > 0 && i.unit_cost > 0)
        .sort((a, b) => {
          const ra = TREND_RANK[a.trend] ?? 3
          const rb = TREND_RANK[b.trend] ?? 3
          if (ra !== rb) return ra - rb
          return b.need - a.need
        })
    })

    const maxBudget = computed(() => {
      return Math.ceil(needItems.value.reduce((sum, i) => sum + i.need * i.unit_cost, 0))
    })

    const step = computed(() => {
      if (maxBudget.value >= 20000) return 1000
      if (maxBudget.value >= 2000) return 100
      return 1
    })

    const recommendations = computed(() => {
      let remaining = budget.value
      const result = []
      for (const item of needItems.value) {
        const fullCost = item.need * item.unit_cost
        let quantity
        if (fullCost <= remaining) {
          quantity = item.need
        } else {
          quantity = Math.floor(remaining / item.unit_cost)
        }
        if (quantity <= 0) continue
        const lineTotal = Math.round(quantity * item.unit_cost * 100) / 100
        remaining -= lineTotal
        result.push({ ...item, quantity, lineTotal })
      }
      return result
    })

    const totalSpent = computed(() =>
      Math.round(recommendations.value.reduce((sum, r) => sum + r.lineTotal, 0) * 100) / 100
    )
    const remainingBudget = computed(() =>
      Math.max(0, Math.round((budget.value - totalSpent.value) * 100) / 100)
    )

    const formatMoney = (value) =>
      Number(value).toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: 2 })

    const formatDate = (dateString) => {
      const date = new Date(dateString)
      if (isNaN(date.getTime())) return dateString
      const locale = currentLocale.value === 'ja' ? 'ja-JP' : 'en-US'
      return date.toLocaleDateString(locale, { year: 'numeric', month: 'short', day: 'numeric' })
    }

    const loadData = async () => {
      try {
        loading.value = true
        error.value = null
        forecasts.value = await api.getDemandForecasts()
        budget.value = maxBudget.value
      } catch (err) {
        error.value = t('restocking.loadFailed')
        console.error('Load error:', err)
      } finally {
        loading.value = false
      }
    }

    const placeOrder = async () => {
      if (recommendations.value.length === 0 || submitting.value) return
      submitting.value = true
      submitError.value = null
      confirmation.value = null
      try {
        confirmation.value = await api.createRestockOrder({
          budget: budget.value,
          items: recommendations.value.map(r => ({
            sku: r.sku,
            name: r.name,
            quantity: r.quantity,
            unit_cost: r.unit_cost,
            warehouse: r.warehouse,
            category: r.category
          }))
        })
      } catch (err) {
        const detail = err.response?.data?.detail
        submitError.value = typeof detail === 'string'
          ? detail
          : Array.isArray(detail) && detail.length
            ? detail.map(d => d.msg).join('; ')
            : t('restocking.orderFailed')
      } finally {
        submitting.value = false
      }
    }

    onMounted(loadData)

    return {
      t,
      loading,
      error,
      budget,
      maxBudget,
      step,
      recommendations,
      totalSpent,
      remainingBudget,
      submitting,
      submitError,
      confirmation,
      currencySymbol,
      translateProductName,
      formatMoney,
      formatDate,
      placeOrder
    }
  }
}
</script>

<style scoped>
.budget-card {
  padding: 1.25rem 1.5rem;
  margin-bottom: 1.5rem;
}

.budget-row {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: 0.75rem;
}

.budget-label {
  font-size: 0.875rem;
  font-weight: 600;
  color: #64748b;
}

.budget-value {
  font-size: 1.5rem;
  font-weight: 700;
  color: #0f172a;
}

.budget-slider {
  width: 100%;
  accent-color: #0f172a;
}

.budget-hint {
  margin-top: 0.5rem;
  font-size: 0.813rem;
  color: #64748b;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 1rem;
  margin-bottom: 1.5rem;
}

.summary-card {
  background: white;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 1rem 1.25rem;
}

.summary-label {
  font-size: 0.813rem;
  color: #64748b;
  margin-bottom: 0.25rem;
}

.summary-value {
  font-size: 1.5rem;
  font-weight: 700;
  color: #0f172a;
}

.num {
  text-align: right;
}

.place-order-btn {
  background: #0f172a;
  color: white;
  border: none;
  border-radius: 6px;
  padding: 0.5rem 1.25rem;
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
}

.place-order-btn:hover:not(:disabled) {
  background: #1e293b;
}

.place-order-btn:disabled {
  background: #cbd5e1;
  cursor: not-allowed;
}

.empty-message,
.empty-card {
  padding: 1.5rem;
  color: #64748b;
  text-align: center;
}

.confirmation {
  background: #f0fdf4;
  border: 1px solid #bbf7d0;
  border-radius: 8px;
  padding: 1rem 1.25rem;
  margin-bottom: 1.5rem;
  color: #0f172a;
}

.confirmation-title {
  font-weight: 700;
  margin-bottom: 0.5rem;
}

.confirmation-details {
  display: flex;
  flex-wrap: wrap;
  gap: 1.5rem;
  font-size: 0.875rem;
  margin-bottom: 0.5rem;
}

.confirmation-link {
  color: #2563eb;
  font-weight: 500;
  font-size: 0.875rem;
}

.submit-error {
  margin-bottom: 1.5rem;
}
</style>
