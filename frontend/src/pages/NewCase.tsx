import { useMarket } from '../market'
import { useEffect, useRef, useState, type DragEvent, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { createCase, deleteDocument, documentPageUrl, errorMessage, getMarkets, uploadDocuments } from '../api'
import { authConfig, isStaff, useSession } from '../session'
import { DocIcon, Spinner } from '../components/Badges'
import { Icon } from '../components/Icons'
import { Crumbs } from '../components/Shell'
import { useToast } from '../components/Toast'
import { docTypeLabel, formatBytes } from '../format'
import type { Case, CaseCreate, DocType, MarketSummary } from '../types'

const COUNTRY_DEFAULTS: Record<string, { language: string; currency: string }> = {
  ID: { language: 'id', currency: 'IDR' },
  VN: { language: 'vi', currency: 'VND' },
  PH: { language: 'tl', currency: 'PHP' },
  SG: { language: 'en', currency: 'SGD' },
  KR: { language: 'ko', currency: 'KRW' },
}

// Government programmes whose eligibility rules live in the market rule pack.
const PROGRAMMES: Record<string, Array<{ id: string; label: string }>> = {
  SG: [{ id: 'efs', label: 'Enterprise Singapore EFS working capital loan' }],
  ID: [{ id: 'kur', label: 'Kredit Usaha Rakyat (KUR)' }],
  KR: [{ id: 'policy_fund', label: '소상공인 정책자금' }],
}

const PURPOSE_LABEL: Record<string, string> = {
  assessment: 'Assess this application',
  credit_bureau: 'Query the credit bureau',
  cross_border_processing: 'Process on Google Cloud outside the country',
}

// Evidence the owner can declare at upload; detection from the page text also runs after intake.
const DECLARABLE_KINDS: Array<{ id: string; label: string }> = [
  { id: '', label: 'Detect automatically' },
  { id: 'business_registration', label: 'Business registration' },
  { id: 'business_permit', label: 'Business permit' },
  { id: 'tax_registration', label: 'Tax registration' },
  { id: 'tax_assessment', label: 'Tax return / assessment' },
  { id: 'tax_clearance', label: 'Tax clearance' },
  { id: 'financial_statement', label: 'Financial statements' },
  { id: 'e_invoice', label: 'E-invoices' },
]

const ACCEPT = '.pdf,.jpg,.jpeg,.png,.webp,application/pdf,image/jpeg,image/png,image/webp'

interface ChecklistItem {
  title: string
  hint: string
  types: DocType[]
  match: RegExp
}

const CHECKLIST: ChecklistItem[] = [
  { title: 'Bank statement', hint: 'Last 6 months, all pages', types: ['bank_statement'], match: /statement|bank|rekening|sao\s*ke/i },
  { title: 'Seller dashboard captures', hint: 'Shopee / Lazada / Tokopedia monthly views', types: ['seller_dashboard'], match: /dashboard|shopee|lazada|tokopedia|tiktok/i },
  { title: 'Receipts or ledger', hint: 'Purchase receipts, logistics slips, handwritten books', types: ['receipt', 'logistics_receipt', 'handwritten_ledger'], match: /receipt|ledger|invoice|nota|resi|bill/i },
  { title: 'Premises photos', hint: 'Storefront, signage, stock on shelves', types: ['premises_photo'], match: /premise|shop|store|front|photo|toko|warung/i },
]

export default function NewCase() {
  const navigate = useNavigate()
  const toast = useToast()
  const picked = useMarket()
  const startCountry = COUNTRY_DEFAULTS[picked] ? picked : 'ID'
  const [form, setForm] = useState<CaseCreate>({
    name: '',
    business_name: '',
    sector: '',
    country: startCountry,
    language: COUNTRY_DEFAULTS[startCountry]!.language,
    currency: COUNTRY_DEFAULTS[startCountry]!.currency,
    requested_amount: null,
    shared: true,
    lender: 'bank-a',
    programmes: [],
    consent_purposes: [],
  })
  const sess = useSession()
  const [markets, setMarkets] = useState<MarketSummary[]>([])
  const [declare, setDeclare] = useState('')
  useEffect(() => {
    getMarkets()
      .then(setMarkets)
      .catch(() => setMarkets([]))
  }, [])
  const market = markets.find((m) => m.market === form.country) ?? null
  const lenders = Object.entries(authConfig()?.lenders ?? { 'bank-a': 'Bank A (demo)', 'bank-b': 'Bank B (demo)' })
  const [creating, setCreating] = useState(false)
  const [created, setCreated] = useState<Case | null>(null)
  const [uploading, setUploading] = useState(false)
  const [dragOver, setDragOver] = useState(false)
  const [removing, setRemoving] = useState<string | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)

  function update<K extends keyof CaseCreate>(key: K, value: CaseCreate[K]) {
    setForm((f) => ({ ...f, [key]: value }))
  }

  function onCountryChange(country: string) {
    const d = COUNTRY_DEFAULTS[country]
    setForm((f) => ({
      ...f,
      country,
      language: d ? d.language : f.language,
      currency: d ? d.currency : f.currency,
      programmes: [],
      consent_purposes: [],
    }))
  }

  async function onCreate(e: FormEvent) {
    e.preventDefault()
    if (!form.name.trim() || !form.business_name.trim()) {
      toast.error('Case name and business name are required')
      return
    }
    if (market && !(form.consent_purposes ?? []).includes('assessment')) {
      toast.error(`Consent to the assessment is required under ${market.privacy_law}`)
      return
    }
    setCreating(true)
    try {
      const c = await createCase({
        ...form,
        name: form.name.trim(),
        business_name: form.business_name.trim(),
        sector: form.sector.trim(),
        market: market?.market ?? null,
        consent_language: form.language,
      })
      setCreated(c)
      toast.success(owner ? 'Application created. Now add your documents.' : 'Case created. Now add documents.')
    } catch (err) {
      toast.error(`Could not create case: ${errorMessage(err)}`)
    } finally {
      setCreating(false)
    }
  }

  async function onFiles(files: FileList | File[] | null) {
    if (!created || !files || files.length === 0) return
    const list = Array.from(files)
    setUploading(true)
    try {
      const c = await uploadDocuments(created.id, list, list.map(() => declare || null))
      setCreated(c)
      toast.success(`Uploaded ${list.length} file${list.length === 1 ? '' : 's'}`)
    } catch (err) {
      toast.error(`Upload failed: ${errorMessage(err)}`)
    } finally {
      setUploading(false)
      if (fileInput.current) fileInput.current.value = ''
    }
  }

  async function onRemove(docId: string) {
    if (!created) return
    setRemoving(docId)
    try {
      setCreated(await deleteDocument(created.id, docId))
    } catch (err) {
      toast.error(`Could not remove document: ${errorMessage(err)}`)
    } finally {
      setRemoving(null)
    }
  }

  function onDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault()
    setDragOver(false)
    void onFiles(e.dataTransfer.files)
  }

  const owner = !isStaff(sess)
  const step = created ? 2 : 1
  const docs = created?.documents ?? []

  return (
    <div className="page">
      <Crumbs items={[{ label: owner ? 'My applications' : 'Portfolio', to: '/' }, { label: owner ? 'New application' : 'New case' }]} />
      <header className="page-head">
        <div>
          <h1 className="page-title">{owner ? 'New application' : 'New case'}</h1>
          <p className="page-sub">
            {owner
              ? 'Tell us about your business, upload your documents, then press Analyse. You will see your cash flow, what is missing and an indicative limit.'
              : 'Describe the applicant, then upload the raw documents. Intake classifies them automatically.'}
          </p>
        </div>
      </header>

      <ol className="stepper" aria-label="Progress">
        <li className={`step${step === 1 ? ' current' : ' done'}`}>
          <span className="step-num">{step > 1 ? <Icon name="check" size={12} /> : '1'}</span>
          <span className="step-label">Applicant</span>
        </li>
        <li className="step-line" aria-hidden="true" />
        <li className={`step${step === 2 ? ' current' : ''}`}>
          <span className="step-num">2</span>
          <span className="step-label">Documents</span>
        </li>
      </ol>

      <div className="newcase-grid">
        <div className="newcase-main">
          <form className="panel form-panel" onSubmit={onCreate}>
            <div className="panel-head">
              <h2 className="panel-title">Applicant</h2>
              {created ? (
                <span className="chip chip-success">
                  <Icon name="check" size={12} /> Created · <span className="mono">{created.id}</span>
                </span>
              ) : null}
            </div>
            <fieldset className="form-grid" disabled={!!created}>
              <label className="field span-2">
                <span className="field-label">Case name</span>
                <input value={form.name} onChange={(e) => update('name', e.target.value)} placeholder="e.g. Warung Ibu Sari — working capital" required />
              </label>
              <label className="field span-2">
                <span className="field-label">Business name</span>
                <input
                  value={form.business_name}
                  onChange={(e) => update('business_name', e.target.value)}
                  placeholder="Legal or trading name as shown on documents"
                  required
                />
              </label>
              <label className="field span-2">
                <span className="field-label">Sector</span>
                <input value={form.sector} onChange={(e) => update('sector', e.target.value)} placeholder="e.g. Grocery retail, Online fashion, Auto repair" />
              </label>
              <label className="field">
                <span className="field-label">Country</span>
                <select value={form.country} onChange={(e) => onCountryChange(e.target.value)}>
                  <option value="SG">Singapore</option>
                  <option value="ID">Indonesia</option>
                  <option value="VN">Vietnam</option>
                  <option value="PH">Philippines</option>
                  <option value="KR">Korea</option>
                  <option value="other">Other</option>
                </select>
                <span className="field-help">Selects the market rule pack, privacy law and number format.</span>
              </label>
              <label className="field">
                <span className="field-label">Document language</span>
                <select value={form.language} onChange={(e) => update('language', e.target.value)}>
                  <option value="id">Indonesian</option>
                  <option value="vi">Vietnamese</option>
                  <option value="tl">Filipino</option>
                  <option value="ko">Korean</option>
                  <option value="zh">Chinese</option>
                  <option value="en">English</option>
                </select>
              </label>
              <label className="field">
                <span className="field-label">Currency</span>
                <select value={form.currency} onChange={(e) => update('currency', e.target.value)}>
                  <option value="IDR">IDR — Indonesian rupiah</option>
                  <option value="VND">VND — Vietnamese dong</option>
                  <option value="PHP">PHP — Philippine peso</option>
                  <option value="SGD">SGD — Singapore dollar</option>
                  <option value="KRW">KRW — Korean won</option>
                  <option value="USD">USD — US dollar</option>
                </select>
              </label>
              <label className="field">
                <span className="field-label">Requested amount</span>
                <div className="input-affix">
                  <span className="affix mono">{form.currency}</span>
                  <input
                    type="number"
                    inputMode="decimal"
                    min={0}
                    step="any"
                    value={form.requested_amount ?? ''}
                    onChange={(e) => update('requested_amount', e.target.value === '' ? null : Number(e.target.value))}
                    placeholder="Optional"
                    className="mono"
                  />
                </div>
              </label>
              {sess.mode === 'workspace' || !isStaff(sess) ? (
                <label className="field">
                  <span className="field-label">Apply to</span>
                  <select value={form.lender ?? ''} onChange={(e) => update('lender', e.target.value)}>
                    {lenders.map(([id, name]) => (
                      <option key={id} value={id}>
                        {name}
                      </option>
                    ))}
                  </select>
                  <span className="field-help">Each lender is a separate tenant with its own credit policy.</span>
                </label>
              ) : null}
              {(PROGRAMMES[form.country] ?? []).map((p) => (
                <label key={p.id} className="share-opt span-2">
                  <input
                    type="checkbox"
                    checked={(form.programmes ?? []).includes(p.id)}
                    onChange={(e) =>
                      update('programmes', e.target.checked ? [...(form.programmes ?? []), p.id] : (form.programmes ?? []).filter((x) => x !== p.id))
                    }
                  />
                  <span>Apply under {p.label} (adds its eligibility rules)</span>
                </label>
              ))}
            </fieldset>
            {!created && market ? (
              <div className="consent-box">
                <div className="consent-head">
                  <Icon name="shield-check" size={14} /> {market.privacy_law}
                  <span className="muted small"> · notice v{market.consent_notice_version}</span>
                </div>
                <p className="consent-text">{market.consent_text}</p>
                {market.consent_purposes.map((pur) => (
                  <label key={pur} className="share-opt">
                    <input
                      type="checkbox"
                      checked={(form.consent_purposes ?? []).includes(pur)}
                      onChange={(e) =>
                        update(
                          'consent_purposes',
                          e.target.checked ? [...(form.consent_purposes ?? []), pur] : (form.consent_purposes ?? []).filter((x) => x !== pur),
                        )
                      }
                    />
                    <span>
                      {PURPOSE_LABEL[pur] ?? pur}
                      {pur === 'assessment' ? ' (required)' : ''}
                    </span>
                  </label>
                ))}
              </div>
            ) : null}
            {!created ? (
              <label className="share-opt">
                <input type="checkbox" checked={form.shared ?? true} onChange={(e) => setForm((f) => ({ ...f, shared: e.target.checked }))} />
                <span>
                  Share this case with other visitors once it is analysed (read-only). Do not upload real customer data.
                </span>
              </label>
            ) : null}
            {!created ? (
              <div className="form-actions">
                <button type="submit" className="btn btn-primary" disabled={creating}>
                  {creating ? <Spinner small /> : null} {owner ? 'Create application and continue' : 'Create case and continue'}
                  {!creating ? <Icon name="chevron-right" /> : null}
                </button>
              </div>
            ) : null}
          </form>

          <section className={`panel upload-panel${created ? '' : ' is-disabled'}`} aria-disabled={!created}>
            <div className="panel-head">
              <h2 className="panel-title">Documents</h2>
              {created ? (
                <span className="muted small">
                  {docs.length} file{docs.length === 1 ? '' : 's'}
                </span>
              ) : null}
            </div>
            {created ? (
              <label className="field declare-kind">
                <span className="field-label">These files are</span>
                <select value={declare} onChange={(e) => setDeclare(e.target.value)}>
                  {DECLARABLE_KINDS.map((k) => (
                    <option key={k.id} value={k.id}>
                      {k.label}
                    </option>
                  ))}
                </select>
                <span className="field-help">Personal IDs, account and phone numbers are masked before any AI reads the page.</span>
              </label>
            ) : null}
            <div
              className={`dropzone${dragOver ? ' over' : ''}${uploading ? ' busy' : ''}`}
              onDragOver={(e) => {
                e.preventDefault()
                if (created) setDragOver(true)
              }}
              onDragLeave={() => setDragOver(false)}
              onDrop={onDrop}
              onClick={() => created && !uploading && fileInput.current?.click()}
              role="button"
              tabIndex={created ? 0 : -1}
              onKeyDown={(e) => {
                if ((e.key === 'Enter' || e.key === ' ') && created) fileInput.current?.click()
              }}
            >
              <input ref={fileInput} type="file" multiple accept={ACCEPT} hidden onChange={(e) => void onFiles(e.target.files)} disabled={!created} />
              {uploading ? (
                <>
                  <Spinner />
                  <div>
                    <strong>Uploading and rendering pages…</strong>
                  </div>
                </>
              ) : (
                <>
                  <div className="dropzone-icon" aria-hidden="true">
                    <Icon name="upload" size={20} />
                  </div>
                  <div>
                    <strong>{created ? 'Drop files here' : 'Create the case first'}</strong>
                    {created ? <span className="muted"> or click to browse</span> : null}
                  </div>
                  <div className="muted small">PDF, JPG, PNG, WEBP · up to 6 months of statements, dashboards, receipts, photos</div>
                </>
              )}
            </div>

            {created && docs.length > 0 ? (
              <ul className="file-rows">
                {docs.map((d) => (
                  <li key={d.doc_id} className="file-row">
                    <img
                      className="file-thumb"
                      src={documentPageUrl(created.id, d.doc_id, 1, 1)}
                      alt=""
                      loading="lazy"
                      onError={(e) => {
                        ;(e.currentTarget as HTMLImageElement).style.visibility = 'hidden'
                      }}
                    />
                    <DocIcon mime={d.mime_type} />
                    <div className="file-text">
                      <div className="file-name truncate" title={d.filename}>
                        {d.filename}
                      </div>
                      <div className="file-meta muted small">
                        {d.pages} page{d.pages === 1 ? '' : 's'} · {formatBytes(d.size_bytes)}
                        {d.doc_type ? ` · ${docTypeLabel(d.doc_type)}` : ''}
                      </div>
                    </div>
                    <button
                      className="icon-btn tip tip-left"
                      data-tip="Remove"
                      aria-label={`Remove ${d.filename}`}
                      onClick={() => void onRemove(d.doc_id)}
                      disabled={removing === d.doc_id}
                    >
                      {removing === d.doc_id ? <Spinner small /> : <Icon name="trash" />}
                    </button>
                  </li>
                ))}
              </ul>
            ) : null}

            {owner ? (
              <div className="form-actions">
                <button
                  className="btn btn-primary"
                  disabled={!created || docs.length === 0 || uploading}
                  onClick={() => created && navigate(`/cases/${created.id}?analyse=1`)}
                >
                  <Icon name="play" /> Analyse my documents
                </button>
                <button className="btn btn-secondary" disabled={!created} onClick={() => created && navigate(`/cases/${created.id}`)}>
                  Go to my dashboard
                </button>
                {created && docs.length === 0 ? <span className="muted small">Add at least one bank statement to analyse.</span> : null}
              </div>
            ) : (
              <div className="form-actions">
                <button className="btn btn-primary" disabled={!created} onClick={() => created && navigate(`/cases/${created.id}`)}>
                  Open workbench <Icon name="chevron-right" />
                </button>
                {created && docs.length === 0 ? <span className="muted small">You can also add documents later from the workbench.</span> : null}
              </div>
            )}
          </section>
        </div>

        <aside className="newcase-side">
          <section className="panel checklist-panel">
            <div className="panel-head">
              <h2 className="panel-title">What to upload</h2>
            </div>
            <ul className="checklist">
              {CHECKLIST.map((item) => {
                const classified = docs.filter((d) => d.doc_type && item.types.includes(d.doc_type)).length
                const guessed = docs.filter((d) => !d.doc_type && item.match.test(d.filename)).length
                const state = classified > 0 ? 'done' : guessed > 0 ? 'partial' : 'todo'
                return (
                  <li key={item.title} className={`check-item check-${state}`}>
                    <span className="check-mark" aria-hidden="true">
                      {state === 'done' ? <Icon name="check" size={12} /> : state === 'partial' ? <Icon name="clock" size={12} /> : null}
                    </span>
                    <div className="check-text">
                      <div className="check-title">{item.title}</div>
                      <div className="check-hint">{item.hint}</div>
                      {classified > 0 ? (
                        <div className="check-status good">
                          {classified} classified at intake
                        </div>
                      ) : guessed > 0 ? (
                        <div className="check-status">
                          {guessed} uploaded · classified after intake
                        </div>
                      ) : null}
                    </div>
                  </li>
                )
              })}
            </ul>
            <p className="muted small checklist-note">
              Document types are confirmed by the Intake stage in the workbench. Missing categories lower the memo's confidence and become challenger objections.
            </p>
          </section>
        </aside>
      </div>
    </div>
  )
}
