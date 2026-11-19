// @vitest-environment node
import { ESLint } from 'eslint'
import { describe, expect, it } from 'vitest'

const eslint = new ESLint({ cwd: process.cwd() })

async function ruleIds(code: string, filePath = 'src/__lint_probe__.tsx') {
  const [result] = await eslint.lintText(code, { filePath })
  return result!.messages.map((m) => m.ruleId)
}

describe('eslint security rules', () => {
  it('bans dangerouslySetInnerHTML in JSX', async () => {
    const ids = await ruleIds(
      'export function X({ html }: { html: string }) {\n  return <div dangerouslySetInnerHTML={{ __html: html }} />\n}\n',
    )
    expect(ids).toContain('no-restricted-syntax')
  })

  it('bans dangerouslySetInnerHTML passed as a props object', async () => {
    const ids = await ruleIds(
      "import { createElement } from 'react'\nexport const y = (h: string) => createElement('div', { dangerouslySetInnerHTML: { __html: h } })\n",
    )
    expect(ids).toContain('no-restricted-syntax')
  })

  it('bans innerHTML assignment', async () => {
    const ids = await ruleIds(
      'export function z(el: HTMLElement, s: string) {\n  el.innerHTML = s\n}\n',
      'src/__lint_probe__.ts',
    )
    expect(ids).toContain('no-restricted-syntax')
  })

  it('allows plain text rendering', async () => {
    const ids = await ruleIds('export function X({ t }: { t: string }) {\n  return <p>{t}</p>\n}\n')
    expect(ids).not.toContain('no-restricted-syntax')
  })
})
