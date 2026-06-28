# Deepfake Lens Design System

## 1. Atmosphere & Identity

Deepfake Lens feels like a local forensic workbench for deciding whether media is a deepfake candidate from the available evidence: dense, quiet, inspectable, and careful about what is known versus what still needs expert review. The signature is a decision-first evidence view: source media, candidate rows, suspiciousness score, and "why flagged" signals appear before procedural case/report controls, so the operator can inspect the material without mistaking detector output for a final conclusion.

## 2. Color

### Palette

| Role | Token | Light | Usage |
| --- | --- | --- | --- |
| Surface/base | `--surface-base` | `#eef2f5` | App background |
| Surface/panel | `--surface-panel` | `#ffffff` | Workbench panels |
| Surface/subtle | `--surface-subtle` | `#f7f9fb` | Nested controls and table headers |
| Surface/inset | `--surface-inset` | `#e3e8ed` | Status bars and recessed blocks |
| Text/primary | `--text-primary` | `#111820` | Headings and primary data |
| Text/secondary | `--text-secondary` | `#52606b` | Secondary labels and caveats |
| Text/tertiary | `--text-tertiary` | `#77838d` | Low emphasis metadata |
| Border/default | `--border-default` | `#c9d2d9` | Panel borders and dividers |
| Border/strong | `--border-strong` | `#9aa9b5` | Inputs and important boundaries |
| Accent/action | `--accent-action` | `#145d72` | Primary local actions |
| Accent/action-hover | `--accent-action-hover` | `#0f4a5a` | Primary hover state |
| Status/review | `--status-review` | `#8a5a00` | Pending analysis and export drafts |
| Status/required | `--status-required` | `#9b2f25` | Verification-required states |
| Status/local | `--status-local` | `#0d6b5f` | Local-first and bounded-success states |

### Rules

- Use status colors only for state meaning, never decoration.
- Review and required states are visible without implying final proof.
- Add a new token before introducing a new color role in UI code.

## 3. Typography

### Scale

| Level | Size | Weight | Line Height | Tracking | Usage |
| --- | --- | --- | --- | --- | --- |
| H1 | `24px` | 700 | 1.2 | 0 | App title |
| H2 | `18px` | 700 | 1.3 | 0 | Workbench panel title |
| H3 | `15px` | 700 | 1.35 | 0 | Status row title |
| Body | `14px` | 400 | 1.5 | 0 | Default UI copy |
| Body/sm | `13px` | 400 | 1.45 | 0 | Secondary text |
| Caption | `12px` | 600 | 1.35 | 0 | Chips, metadata, table headers |
| Mono | `12px` | 500 | 1.45 | 0 | Hashes, paths, JSON output |

### Font Stack

- Primary: system UI stack with Segoe UI first for a Windows-local tool feel.
- Mono: ui-monospace, SFMono-Regular, Consolas, Liberation Mono, monospace.

### Rules

- Keep letter spacing at 0.
- Use monospace for paths, hashes, JSON, counters, and operational identifiers.
- Avoid oversized marketing type; this is a tool surface.
- Korean localized screens keep the forensic English status tokens visible and add Korean explanatory copy beside them, rather than replacing the operational token.
- CJK copy should use conservative line wrapping and must be checked at 375px for clipping or page-level horizontal overflow.

## 4. Spacing & Layout

### Base Unit

All spacing derives from a 4px base.

| Token | Value | Usage |
| --- | --- | --- |
| `--space-1` | `4px` | Tight inline spacing |
| `--space-2` | `8px` | Field gaps |
| `--space-3` | `12px` | Compact panel padding |
| `--space-4` | `16px` | Standard panel padding |
| `--space-5` | `20px` | Workbench group gap |
| `--space-6` | `24px` | Page rhythm |

### Grid

- Max content width: 1480px.
- Desktop: 12-column operational grid with source input, deepfake-candidate review, and media candidates in the first row. Procedural guardrails remain visible but secondary.
- Tablet: two-column stacked workbench.
- Mobile: single-column flow with no page-level horizontal scroll.

### Rules

- Fixed-format operational elements use explicit min sizes and responsive grid tracks.
- Tables may scroll inside their own container; the page itself must not overflow.
- Browser QA must preserve the operator decision path at 375px, 768px, and
  1280px: evidence source, deepfake-candidate review, media/video candidates,
  analysis status, verification status, export, and report.

## 5. Components

### Workbench Panel

- **Structure**: section/article with title, status chip row, body, and optional command controls.
- **Variants**: source, decision, queue, state, artifact, guardrail.
- **Spacing**: `--space-3` internal compact rhythm.
- **States**: pending, required, local, draft.
- **Accessibility**: semantic headings and ARIA labels for grouped controls.
- **Motion**: none beyond hover/focus feedback.

### Decision Panel

- **Structure**: the first inspection question, current candidate-signal state, evidence count, and a short reason prompt.
- **Purpose**: answer "is this media a deepfake candidate?" using score, why-flagged evidence, source context, and missing checks.
- **Required copy**: keep `Deepfake candidate review`, `why flagged`, `Operator decision still required`, `candidate-unvalidated`, and `detector output requires review` visible.
- **Claim boundary**: never present the panel as a confirmed fake, confirmed authentic, court submission guarantee, or full-release readiness statement.

### Status Chip

- **Structure**: inline text token with semantic color variant.
- **Variants**: local, review, required, neutral.
- **Spacing**: `--space-1` and `--space-2`.
- **States**: static, non-dismissable.
- **Accessibility**: text carries the meaning; color is supplemental.
- **Required copy**: keep `candidate-unvalidated`, `verification required`,
  `detector output requires expert review`, `export draft`, and
  `report not court-ready until reviewed` visible when the screen is localized.

### Case Ledger

- **Structure**: compact guardrail block after the decision/candidate row with case identifier, evidence source authorization, hash/check, and custody/audit notes.
- **Variants**: local draft, authorization required, hash/check pending, custody/audit pending.
- **Spacing**: `--space-2` by `--space-3` cell rhythm with table-like dividers.
- **States**: static pending states until a scan/report artifact supplies case metadata.
- **Accessibility**: the row has an ARIA label and text tokens carry status meaning.

### Command Form

- **Structure**: labelled controls in compact CSS grid.
- **Variants**: source scan, result review, operations.
- **Spacing**: `--space-2` field gap.
- **States**: hover, active, focus, disabled.
- **Accessibility**: each input has label text or an accessible placeholder-like label.

## 6. Motion & Interaction

### Timing

| Type | Duration | Easing | Usage |
| --- | --- | --- | --- |
| Micro | `120ms` | ease-out | Button press and hover |
| Standard | `180ms` | ease-in-out | Tab and control feedback |

### Rules

- Animate color, background, border, opacity, and transform only.
- Every button and input has a visible focus state.
- Respect reduced motion by keeping movement minimal.

## 7. Depth & Surface

### Strategy

Use borders-only with subtle tonal shifts. This keeps the interface inspectable and familiar for a Windows-local evidence tool.

| Type | Value | Usage |
| --- | --- | --- |
| Default | `1px solid var(--border-default)` | Panels and table dividers |
| Strong | `1px solid var(--border-strong)` | Inputs and active boundaries |
| Subtle tonal shift | `var(--surface-subtle)` | Nested controls |

No decorative shadows, gradients, or floating marketing cards.
