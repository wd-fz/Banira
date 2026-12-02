import vue from 'eslint-plugin-vue'
import tseslint from 'typescript-eslint'
import parser from 'vue-eslint-parser'

export default [
  { ignores: ['dist/**', 'playwright-report/**', 'test-results/**'] },
  { files: ['**/*.ts'], languageOptions: { parser: tseslint.parser } },
  {
    files: ['**/*.vue'],
    languageOptions: { parser, parserOptions: { parser: tseslint.parser, sourceType: 'module' } },
    plugins: { vue },
    rules: {
      'vue/no-parsing-error': 'error',
      'vue/no-mutating-props': 'error',
      'vue/require-v-for-key': 'error',
      'vue/valid-v-model': 'error',
    },
  },
  {
    files: ['src/views/**/*.{vue,ts}', 'src/layouts/**/*.{vue,ts}'],
    rules: {
      'no-restricted-imports': ['error', {
        patterns: [{ group: ['@m3ui-vue/*', 'miuix-vue', 'konsta', 'konsta/*'], message: 'Use the Banira UI component interfaces.' }],
      }],
    },
  },
]
