import { createApp } from 'vue'
import {
  ElAlert, ElButton, ElCard, ElCheckbox, ElCol, ElDatePicker, ElDialog, ElDrawer,
  ElDropdown, ElDropdownItem, ElDropdownMenu, ElEmpty, ElForm, ElFormItem, ElIcon,
  ElInput, ElInputNumber, ElLoading, ElOption, ElPagination, ElRadioButton, ElRadioGroup,
  ElRow, ElSelect, ElSlider, ElSpace, ElStatistic, ElSwitch, ElTabPane, ElTabs,
  ElTable, ElTableColumn, ElTag,
} from 'element-plus'
import {
  ArrowDown, ArrowRight, ArrowUp, Check, Close, Collection, Connection, Delete, Download,
  Grid, Link, List, Lock, Minus, Monitor, Picture, Refresh, SwitchButton, Tickets, Upload,
} from '@element-plus/icons-vue'
import 'element-plus/dist/index.css'
import 'element-plus/theme-chalk/dark/css-vars.css'
import './styles/workspace.css'
import App from './App.vue'
import router from './router'

const app = createApp(App)
const components = {
  ElAlert, ElButton, ElCard, ElCheckbox, ElCol, ElDatePicker, ElDialog, ElDrawer,
  ElDropdown, ElDropdownItem, ElDropdownMenu, ElEmpty, ElForm, ElFormItem, ElIcon,
  ElInput, ElInputNumber, ElOption, ElPagination, ElRadioButton, ElRadioGroup, ElRow,
  ElSelect, ElSlider, ElSpace, ElStatistic, ElSwitch, ElTabPane, ElTabs, ElTable,
  ElTableColumn, ElTag, ArrowDown, ArrowRight, ArrowUp, Check, Close, Collection,
  Connection, Delete, Download, Grid, Link, List, Lock, Minus, Monitor, Picture,
  Refresh, SwitchButton, Tickets, Upload,
}
for (const [name, component] of Object.entries(components)) app.component(name, component)
app.use(ElLoading)
app.use(router)
app.mount('#app')
