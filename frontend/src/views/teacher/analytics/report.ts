// The analysis HTML and CSV tables use the same dashboard data.
import {
  assignmentDetail, assignmentInsights, dashboardInsights, displayRate, knowledgeDetail, knowledgeInsights, level, levelNames, percent,
} from '../../../app/analytics'
import type { Dashboard, Level } from '../../../app/analytics'
import { downloadBlob } from '../../../app/download'
import { formatDate } from '../../../app/format'

const escape = (value: unknown) => String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]!)
const tones: Record<Level, string> = { none: '#8a8494', limited: '#6c6871', low: '#d1453b', mid: '#d18b00', good: '#2f6fdb', high: '#1f9a6e' }

function bar(value: number | null) {
  const tone = tones[level(value)]
  return `<span class="bar"><span class="fill" style="width:${value ?? 0}%;background:${tone}"></span></span><b style="color:${tone}">${percent(value)}</b>`
}
const badge = (value: Level) => `<span class="badge" style="color:${tones[value]};background:${tones[value]}1a">${levelNames[value]}</span>`
const list = (lines: string[]) => lines.length ? `<ul class="insights">${lines.map(line => `<li>${escape(line)}</li>`).join('')}</ul>` : ''
function table(headers: string[], rows: (string | number)[][], numeric: number[] = []) {
  if (!rows.length) return '<p class="muted">暂无数据。</p>'
  const cell = (tag: string, value: string | number, index: number) => `<${tag}${numeric.includes(index) ? ' class="num"' : ''}>${value}</${tag}>`
  return `<table><thead><tr>${headers.map((header, index) => cell('th', escape(header), index)).join('')}</tr></thead><tbody>${
    rows.map(row => `<tr>${row.map((value, index) => cell('td', value, index)).join('')}</tr>`).join('')}</tbody></table>`
}

export interface ReportOptions { title: string; scope: string }

export function buildReport(board: Dashboard, options: ReportOptions) {
  const { kpis } = board
  const generated = formatDate(new Date().toISOString())
  const sections: string[] = []
  const toc: string[] = []
  const number = () => ['一', '二', '三', '四', '五', '六', '七', '八', '九', '十'][toc.length]
  const section = (id: string, title: string, body: string) => {
    toc.push(`<li><a href="#${id}">${escape(title)}</a></li>`)
    sections.push(`<section id="${id}"><h2>${escape(title)}</h2>${body}</section>`)
  }

  section('summary', `${number()}、总体概况`, `
    <div class="kpis">
      ${[
        ['学生', `${kpis.students} 人`], ['作业', `${kpis.assignments} 份`], ['提交率', percent(kpis.submissionRate)], ['平均得分率', percent(kpis.averageRate)],
        ['中位数', percent(kpis.medianRate)], ['标准差', kpis.deviation ?? '—'], ['及格率', percent(kpis.passRate)], ['优秀率', percent(kpis.excellentRate)],
        ['待批改', `${kpis.pending} 份`], ['知识点', kpis.knowledgePoints ? `${kpis.knowledgePoints} 个` : '未标注'], ['需关注学生', `${board.attention.length} 人`],
      ].map(([label, value]) => `<div class="kpi"><span>${escape(label)}</span><strong>${escape(value)}</strong></div>`).join('')}
    </div>
    <h3>主要结论</h3>${list(dashboardInsights(board))}
    <h3>分数段分布</h3>
    ${table(['分数段', '份数', '占比'], board.distribution.map(item => [item.label, item.count, kpis.graded ? `${Math.round(item.count * 1000 / kpis.graded) / 10}%` : '—']), [1, 2])}`)

  section('assignments', `${number()}、作业成绩走势`, table(
    ['作业', '发布日期', '提交', '提交率', '平均得分率', '中位数', '及格率', '最高', '最低', '待批改'],
    board.assignments.map(item => [escape(item.title), item.date, `${item.submitted}/${item.expected}`, percent(item.submissionRate), bar(item.averageRate),
      percent(item.medianRate), percent(item.passRate), percent(item.best), percent(item.worst), item.pending]), [2, 3, 5, 6, 7, 8, 9]))

  if (board.knowledge.length) section('knowledge', `${number()}、知识点掌握情况`, `
    <p class="muted">知识点按有作答的题目汇总。作答少于 ${board.prepared.rules.samples} 次时暂不判断掌握程度。</p>
    ${table(['知识点', '题数', '作业数', '作答', '学生', '得分率', '满分率', '水平'],
      board.knowledge.map(item => [escape(item.name), item.questions, item.assignments, item.answers, item.students, bar(item.rate), percent(item.fullRate), badge(item.level)]), [1, 2, 3, 4, 6])}`)

  const classes = board.classes.filter(item => item.submitted)
  const scoredKnowledge = board.knowledge.filter(item => item.rate != null)
  if (classes.length > 1 && scoredKnowledge.length) {
    section('matrix', `${number()}、班级 × 知识点`, table(['班级', ...scoredKnowledge.map(item => item.name)],
      classes.map(item => [escape(item.name), ...scoredKnowledge.map(point => {
        const value = item.knowledge.get(point.name) ?? null
        return `<span class="cell" style="background:${tones[level(value)]}${value == null ? '33' : 'd9'}">${percent(value)}</span>`
      })]), scoredKnowledge.map((_, index) => index + 1)))
  }

  const details = board.knowledge.map(item => knowledgeDetail(board, item.name)).filter(item => item !== null)
  if (details.length) section('compare', `${number()}、同知识点题目对比`, details.length ? details.map(detail => `
    <article class="block">
      <h3>${escape(detail.stat.name)} <small>${percent(detail.stat.rate)} · ${detail.stat.questions} 道题</small> ${badge(detail.stat.level)}</h3>
      ${list(knowledgeInsights(detail))}
      ${table(['作业 · 题号', '题型', '题干', '作答', '得分率', '满分率', '与该知识点相比'], detail.questions.map(question => [
        `${escape(question.assignmentTitle)} · 第${question.number}题`, question.typeLabel, `<span class="clip">${escape(question.content)}</span>`, question.answers, bar(question.rate), percent(question.fullRate),
        question.rate == null || detail.stat.rate == null ? '—' : `${question.rate >= detail.stat.rate ? '+' : ''}${Math.round((question.rate - detail.stat.rate) * 10) / 10}`,
      ]), [3, 5, 6])}
      ${detail.byClass.length > 1 ? `<p class="muted">各班：${detail.byClass.map(item => `${escape(item.name)} ${percent(item.rate)}`).join('；')}</p>` : ''}
      ${detail.students.some(item => item.answers >= detail.minimum && item.rate != null && item.rate < 60) ? `<p class="muted">低于 60% 的学生：${detail.students.filter(item => item.answers >= detail.minimum && item.rate != null && item.rate < 60).map(item => `${escape(item.name)}（${percent(item.rate)}）`).join('、')}</p>` : ''}
    </article>`).join('') : '<p class="muted">还没有标注知识点的题目。</p>')

  section('classes', `${number()}、班级对比`, table(['班级', '学生', '应交', '已交', '提交率', '平均得分率', '及格率', '优秀率'],
    board.classes.map(item => [escape(item.name), item.students, item.expected, item.submitted, percent(item.submissionRate), bar(item.averageRate), percent(item.passRate), percent(item.excellentRate)]), [1, 2, 3, 4, 6, 7]))

  section('students', `${number()}、学生成绩`, table(['学生', '班级', '提交', '逾期未交', '长期未交', '平均得分率', '最高', '最低', '相对班均趋势', '薄弱知识点'],
    [...board.students].sort((a, b) => (b.averageRate ?? -1) - (a.averageRate ?? -1)).map(item => [
      escape(item.name), escape(item.classNames), `${item.submitted}/${item.assigned}`, item.missing, item.overdueOpen, bar(item.averageRate), percent(item.best), percent(item.worst),
      item.trend == null ? '—' : `${item.trend > 0 ? '+' : ''}${item.trend}`, escape(item.weakest.map(name => `${name}（${item.evidence.get(name)} 次）`).join('、') || '—'),
    ]), [2, 3, 4, 6, 7, 8]))

  section('attention', `${number()}、需要关注的学生`, table(['学生', '班级', '平均得分率', '优先级', '依据'],
    board.attention.map(item => [escape(item.name), escape(item.classNames), bar(item.averageRate), escape(item.priority ?? ''), escape(item.reasons.join(' · '))])))

  section('questions', `${number()}、逐题分析`, board.assignments.map(item => {
    const detail = assignmentDetail(board, item.id)!
    return `<article class="block"><h3>${escape(item.title)} <small>${item.date} · 平均 ${percent(item.averageRate)}</small></h3>
      ${list(assignmentInsights(detail))}
      ${table(['题号', '题型', '知识点', '题干', '作答', '得分率', '满分率'], detail.questions.map(question => [
        question.number, question.typeLabel, escape(question.knowledge.join('、') || '—'), `<span class="clip">${escape(question.content)}</span>`, question.answers, bar(question.rate), percent(question.fullRate),
      ]), [0, 4, 6])}</article>`
  }).join('') || '<p class="muted">这个范围内没有作业。</p>')

  return `<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>${escape(options.title)}</title>
<style>
:root { color-scheme: light; --ink: #1d1b22; --muted: #6b6675; --line: #e6e1ec; --soft: #f6f3fa; --accent: #5c4496; }
* { box-sizing: border-box; }
body { margin: 0; font: 14px/1.6 "Noto Sans SC", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif; color: var(--ink); background: #fff; }
main { max-width: 1080px; margin: 0 auto; padding: 40px 28px 64px; }
header.cover { padding: 30px 32px; border-radius: 24px; background: linear-gradient(135deg, #efe8fb, #e6f4ee); margin-bottom: 28px; }
header.cover h1 { margin: 0 0 6px; font-size: 28px; letter-spacing: -.01em; }
header.cover p { margin: 2px 0; color: var(--muted); }
nav ul { columns: 2; margin: 0 0 24px; padding: 0; list-style: none; color: var(--accent); }
nav li { margin: 2px 0; }
nav a { color: inherit; text-decoration: none; }
section { margin-top: 34px; }
h2 { font-size: 20px; padding-bottom: 6px; border-bottom: 2px solid var(--accent); margin: 0 0 14px; }
h3 { font-size: 16px; margin: 18px 0 8px; }
h3 small { font-weight: 500; color: var(--muted); font-size: 13px; }
.muted { color: var(--muted); font-size: 13px; }
.kpis { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; }
.kpi { padding: 12px 14px; border-radius: 14px; background: var(--soft); }
.kpi span { display: block; color: var(--muted); font-size: 12px; }
.kpi strong { font-size: 20px; }
.insights { margin: 6px 0 10px; padding-left: 20px; }
.insights li { margin: 3px 0; }
table { width: 100%; border-collapse: collapse; margin: 8px 0 14px; font-size: 13px; }
th { text-align: left; color: var(--muted); font-weight: 600; font-size: 12px; border-bottom: 1px solid var(--line); padding: 6px 8px; white-space: nowrap; }
td { border-bottom: 1px solid var(--line); padding: 6px 8px; vertical-align: middle; }
.num { text-align: right; font-variant-numeric: tabular-nums; }
.bar { display: inline-block; width: 70px; height: 7px; margin-right: 8px; border-radius: 99px; background: #ece8f1; vertical-align: middle; overflow: hidden; }
.fill { display: block; height: 100%; border-radius: inherit; }
.badge { display: inline-block; padding: 1px 8px; border-radius: 99px; font-size: 12px; font-weight: 600; }
.cell { display: inline-block; min-width: 54px; padding: 2px 6px; border-radius: 6px; color: #fff; font-weight: 700; text-align: center; }
.clip { display: inline-block; max-width: 320px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; vertical-align: bottom; }
.block { padding: 4px 0 8px; border-bottom: 1px dashed var(--line); }
footer { margin-top: 40px; color: var(--muted); font-size: 12px; text-align: center; }
@media print {
  main { padding: 0; }
  header.cover { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  section { break-inside: auto; } .block, tr { break-inside: avoid; }
  .bar, .fill, .cell, .badge, .kpi { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  nav { display: none; }
}
@media (max-width: 720px) { .kpis { grid-template-columns: repeat(2, 1fr); } nav ul { columns: 1; } }
</style></head>
<body><main>
<header class="cover"><h1>${escape(options.title)}</h1><p>范围：${escape(options.scope)}</p><p>生成时间：${escape(generated)} · 数据截至 ${escape(formatDate(board.prepared.facts.generatedAt))}</p></header>
<nav aria-label="目录"><ul>${toc.join('')}</ul></nav>
${sections.join('\n')}
<footer>由 Banira 学情分析生成 · 得分率 = 得分 ÷ 满分；水平：优秀 ≥85%，良好 75–84%，待巩固 60–74%，薄弱 &lt;60%。在浏览器中选择「打印」可另存为 PDF。</footer>
</main></body></html>`
}

function csv(rows: (string | number | null)[][]) {
  const cell = (value: string | number | null) => {
    const text = value == null ? '' : String(value)
    // Leading =, +, - or @ would run as a formula in a spreadsheet.
    const safe = /^[=+\-@]/.test(text) && typeof value === 'string' ? `'${text}` : text
    return /[",\n]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe
  }
  return '﻿' + rows.map(row => row.map(cell).join(',')).join('\r\n')
}

export type CsvKind = 'students' | 'knowledge' | 'questions'
export const csvNames: Record<CsvKind, string> = { students: '学生汇总', knowledge: '知识点汇总', questions: '题目明细' }

export function buildCsv(board: Dashboard, kind: CsvKind) {
  if (kind === 'students') {
    const names = board.knowledge.map(item => item.name)
    return csv([
      ['学生', '用户名', '班级', '布置', '提交', '逾期未交', '长期未交', '待批改', '平均得分率', '最高', '最低', '相对班均趋势', ...names.map(name => `知识点:${name}`)],
      ...board.students.map(item => [item.name, item.username, item.classNames, item.assigned, item.submitted, item.missing, item.overdueOpen, item.pending,
        displayRate(item.averageRate), displayRate(item.best), displayRate(item.worst), item.trend,
        ...names.map(name => displayRate(item.knowledge.get(name)))]),
    ])
  }
  if (kind === 'knowledge') {
    const classes = board.classes.filter(item => item.submitted)
    return csv([
      ['知识点', '题数', '作业数', '作答次数', '学生数', '得分率', '满分率', '水平', ...classes.map(item => `班级:${item.name}`)],
      ...board.knowledge.map(item => [item.name, item.questions, item.assignments, item.answers, item.students, displayRate(item.rate), displayRate(item.fullRate),
        levelNames[item.level], ...classes.map(group => displayRate(group.knowledge.get(item.name)))]),
    ])
  }
  return csv([
    ['作业', '发布日期', '题号', '题型', '知识点', '题干', '满分(分)', '作答', '得分率', '满分率'],
    ...[...board.questions].sort((a, b) => a.publishedAt.localeCompare(b.publishedAt) || a.number - b.number).map(item => [
      item.assignmentTitle, item.publishedAt.slice(0, 10), item.number, item.typeLabel, item.knowledge.join('、'), item.content,
      item.maxUnits / 100, item.answers, displayRate(item.rate), displayRate(item.fullRate),
    ]),
  ])
}

export function download(name: string, content: string, type: string) {
  downloadBlob(name, new Blob([content], { type }))
}
