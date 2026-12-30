import { argbFromRgb, hexFromArgb, QuantizerCelebi, Score } from '@material/material-color-utilities'
import { isHexColor } from '../../app/interfaceMode'

// Sample locally. Only a chosen six-digit seed can enter a preference request.
export async function imagePalette(file: File) {
  if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type) || file.size > 8 * 1024 * 1024) {
    throw new Error('请选择 8 MB 以内的 PNG、JPEG 或 WebP 图片。')
  }
  const size = 112
  const image = await createImageBitmap(file, { resizeWidth: size, resizeHeight: size })
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = size
  const context = canvas.getContext('2d')
  try {
    if (!context) throw new Error()
    context.drawImage(image, 0, 0, size, size)
  } finally {
    image.close()
  }
  const pixels = context.getImageData(0, 0, size, size).data
  const opaque: number[] = []
  for (let i = 0; i < pixels.length; i += 4) {
    if (pixels[i + 3]! >= 128) opaque.push(argbFromRgb(pixels[i]!, pixels[i + 1]!, pixels[i + 2]!))
  }
  if (!opaque.length) throw new Error('图片中没有可提取的颜色。')
  const colors = QuantizerCelebi.quantize(opaque, 64)
  return Score.score(colors, { desired: 5, filter: false }).map(hexFromArgb).filter(isHexColor)
}
