import './styles.css'
import type { EngineKit } from '../registry'
import IosButton from './IosButton.vue'
import IosChip from './IosChip.vue'
import IosSwitch from './IosSwitch.vue'

export const konstaKit: EngineKit = {
  id: 'konsta',
  label: 'iOS 液态玻璃',
  Button: IosButton,
  Chip: IosChip,
  Switch: IosSwitch,
}
