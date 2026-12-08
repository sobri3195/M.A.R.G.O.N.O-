import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ShieldCheck } from 'lucide-react'
import { z } from 'zod'

type Purpose = 'login' | 'grant' | 'withdraw'
type Session = { is_demo: boolean; user: { id: string; email: string; role: 'ADMIN' | 'USER' } | null }
type Consent = {
  status: 'PENDING' | 'GRANTED' | 'REVOKED'
  notice_version: string | null
  scope: string | null
  granted_at: string | null
  revoked_at: string | null
}
type Subject = { id: string; full_name: string; email: string; handle: string | null; is_demo: boolean; consent: Consent }
type Delivery = { demo_link: string | null }
type Proof = { subject_name: string | null; subject_handle: string | null; operator_email: string | null; notice_version: string | null; scope: string | null; gravatar_available: boolean }
type Confirmed = { status: 'SIGNED_IN' | 'GRANTED' | 'REVOKED'; withdrawal_link: string | null }
type FieldErrors = Record<string, string[] | undefined>

class ApiError extends Error {
  constructor(message: string, readonly fields: FieldErrors = {}) {
    super(message)
  }
}

export async function api<T>(path: string, data?: object): Promise<T> {
  const response = await fetch(`/api${path}`, data && {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  })
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new ApiError(typeof body.detail === 'string' ? body.detail : 'Layanan belum tersedia.', body.errors)
  }
  return response.status === 204 ? undefined as T : response.json() as Promise<T>
}

const email = z.string().trim().max(320, 'Email maksimal 320 karakter.').email('Masukkan alamat email yang valid.')
const subjectForm = z.object({
  full_name: z.string().trim().min(2, 'Nama minimal 2 karakter.').max(120, 'Nama maksimal 120 karakter.'),
  email,
  handle: z.string().trim().max(255, 'Handle maksimal 255 karakter.')
    .regex(/^@?[a-zA-Z0-9_.-]+$|^$/, 'Gunakan huruf ASCII, angka, atau simbol . _ -.'),
})
const consentLabels = { PENDING: 'Menunggu persetujuan', GRANTED: 'Persetujuan aktif', REVOKED: 'Persetujuan ditarik' }
const proofTitles: Record<Purpose, string> = {
  login: 'Konfirmasi masuk', grant: 'Persetujuan subjek', withdraw: 'Konfirmasi penarikan',
}

function Field({ id, label, type = 'text', error, placeholder }: {
  id: string; label: string; type?: string; error?: string; placeholder?: string
}) {
  return (
    <div className="workflow-field">
      <label htmlFor={id}>{label}</label>
      <input id={id} name={id} type={type} placeholder={placeholder} aria-invalid={Boolean(error)}
        aria-describedby={error ? `${id}-error` : undefined} />
      {error && <small className="workflow-error" id={`${id}-error`}>{error}</small>}
    </div>
  )
}

function ErrorMessage({ error }: { error: Error | null }) {
  return error && <p className="workflow-error" role="alert">{error.message}</p>
}

function LoginForm() {
  const [error, setError] = useState<string>()
  const request = useMutation({ mutationFn: (address: string) => api<Delivery>('/auth/login', { email: address }) })
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const result = email.safeParse(new FormData(event.currentTarget).get('email'))
    if (result.success) {
      setError(undefined)
      request.mutate(result.data)
    } else {
      setError(result.error.issues[0]?.message)
      request.reset()
    }
  }
  return (
    <form className="workflow-form" onSubmit={submit} noValidate>
      <Field id="email" label="Email operator" type="email" error={error ?? (request.error instanceof ApiError ? request.error.fields.email?.[0] : undefined)} />
      <button className="button primary" disabled={request.isPending}>Kirim tautan masuk</button>
      {request.isSuccess && <p role="status">Periksa kotak masuk untuk melanjutkan.</p>}
      <ErrorMessage error={request.error} />
    </form>
  )
}

function CreateSubject({ demo }: { demo: boolean }) {
  const queryClient = useQueryClient()
  const [errors, setErrors] = useState<FieldErrors>({})
  const create = useMutation({
    mutationFn: (data: z.infer<typeof subjectForm>) => api<Subject>('/subjects', { ...data, handle: data.handle || null }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['subjects'] }),
  })
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const input = Object.fromEntries(new FormData(form))
    const result = subjectForm.safeParse(input)
    if (!result.success) {
      setErrors(result.error.flatten().fieldErrors)
      create.reset()
      return
    }
    if (demo && !/^[a-z0-9][a-z0-9._+-]{0,63}@example\.invalid$/i.test(result.data.email)) {
      setErrors({ email: ['Gunakan alamat sintetis @example.invalid.'] })
      create.reset()
      return
    }
    setErrors({})
    create.mutate(result.data, { onSuccess: () => form.reset() })
  }
  const serverErrors = create.error instanceof ApiError ? create.error.fields : {}
  return (
    <form className="workflow-form" onSubmit={submit} noValidate>
      <h3>Tambah subjek</h3>
      {demo && <p>Gunakan nama rekaan dan email @example.invalid.</p>}
      <Field id="full_name" label="Nama lengkap" error={errors.full_name?.[0] ?? serverErrors.full_name?.[0]} />
      <Field id="email" label="Email subjek" type="email" placeholder={demo ? 'subjek@example.invalid' : undefined} error={errors.email?.[0] ?? serverErrors.email?.[0]} />
      <Field id="handle" label="Handle (opsional)" error={errors.handle?.[0] ?? serverErrors.handle?.[0]} />
      <button className="button primary" disabled={create.isPending}>Simpan subjek</button>
      {create.isSuccess && <p role="status">Subjek tersimpan. Minta persetujuan melalui daftar subjek.</p>}
      <ErrorMessage error={create.error} />
    </form>
  )
}

function DeliveryResult({ data, description }: { data: Delivery | undefined; description: string }) {
  if (!data) return null
  return data.demo_link
    ? <a className="workflow-link" href={data.demo_link}>{description} demo</a>
    : <p role="status">Tautan akan dikirim jika permintaan dapat diproses. Periksa kotak masuk.</p>
}

export type RadarSubject = { id: string; name: string }

function SubjectItem({ subject, onRadar }: { subject: Subject; onRadar: (subject: RadarSubject) => void }) {
  const action = subject.consent.status === 'GRANTED' ? 'withdraw' : 'invite'
  const request = useMutation({ mutationFn: () => api<Delivery>(`/subjects/${subject.id}/${action}`, {}) })
  return (
    <li className="workflow-subject">
      <div className="workflow-subject-heading">
        <div><strong>{subject.full_name}</strong><p>{subject.email}{subject.handle && ` · ${subject.handle}`}</p></div>
        <span className={`status ${subject.consent.status === 'GRANTED' ? 'confirmed' : 'pending'}`}>{consentLabels[subject.consent.status]}</span>
      </div>
      {subject.consent.notice_version && (
        <p>Versi {subject.consent.notice_version} · {new Date(subject.consent.revoked_at ?? subject.consent.granted_at ?? '').toLocaleString('id-ID')}</p>
      )}
      <button type="button" className="button ghost" disabled={request.isPending} onClick={() => request.mutate()}>
        {action === 'invite' ? 'Minta persetujuan' : 'Kirim tautan penarikan'}
      </button>
      {subject.consent.status === 'GRANTED' && (
        <button type="button" className="button ghost" onClick={() => onRadar({ id: subject.id, name: subject.full_name })}>Buka Radar Akun</button>
      )}
      <DeliveryResult data={request.data} description={action === 'invite' ? 'Buka halaman persetujuan' : 'Buka halaman penarikan'} />
      <ErrorMessage error={request.error} />
    </li>
  )
}

export function ConsentWorkspace({ onRadar, onLogout }: { onRadar: (subject: RadarSubject) => void; onLogout: () => void }) {
  const queryClient = useQueryClient()
  const session = useQuery({ queryKey: ['session'], queryFn: () => api<Session>('/session'), retry: false })
  const operator = session.data?.user
  const subjects = useQuery({
    queryKey: ['subjects', operator?.id], queryFn: () => api<Subject[]>('/subjects'), enabled: Boolean(operator), retry: false,
  })
  const demo = useMutation({
    mutationFn: () => api<Session>('/auth/demo', {}),
    onSuccess: (state) => queryClient.setQueryData(['session'], state),
  })
  const logout = useMutation({
    mutationFn: () => api<void>('/auth/logout', {}),
    onSuccess: async () => {
      onLogout()
      queryClient.setQueryData<Session>(['session'], (state) => state && { ...state, user: null })
      queryClient.removeQueries({ queryKey: ['subjects'] })
      await queryClient.invalidateQueries({ queryKey: ['session'] })
    },
  })
  return (
    <section className="panel workflow" id="akses" aria-labelledby="workflow-title">
      <div className="panel-heading">
        <span className="panel-icon"><ShieldCheck size={18} /></span>
        <h2 id="workflow-title">Subjek &amp; consent</h2>
        {session.data?.is_demo && <span className="panel-aside demo">[DEMO]</span>}
      </div>
      <div className="workflow-body">
        {session.isPending && <p role="status">Memuat sesi…</p>}
        <ErrorMessage error={session.error} />
        {session.data && !operator && (
          session.data.is_demo
            ? <div><button type="button" className="button primary" disabled={demo.isPending} onClick={() => demo.mutate()}>Masuk mode demo</button><ErrorMessage error={demo.error} /></div>
            : <LoginForm />
        )}
        {operator && session.data && (
          <>
            <div className="workflow-operator"><span>{operator.email} · {operator.role}</span>
              <button type="button" className="button ghost" disabled={logout.isPending} onClick={() => logout.mutate()}>Keluar</button>
            </div>
            <ErrorMessage error={logout.error} />
            <div className="workflow-columns">
              <CreateSubject demo={session.data.is_demo} />
              <div className="workflow-list">
                <h3>Daftar subjek</h3>
                {subjects.isPending && <p role="status">Memuat subjek…</p>}
                {subjects.data?.length === 0 && <p>Belum ada subjek.</p>}
                <ErrorMessage error={subjects.error} />
                <ul>{subjects.data?.map((subject) => <SubjectItem subject={subject} key={`${subject.id}-${subject.consent.status}`} onRadar={onRadar} />)}</ul>
              </div>
            </div>
          </>
        )}
      </div>
    </section>
  )
}

function ConfirmationPage({ children, title }: { children: ReactNode; title: string }) {
  return (
    <main className="proof-page">
      <section className="panel workflow">
        <div className="panel-heading"><span className="panel-icon"><ShieldCheck size={18} /></span><h1>{title}</h1></div>
        <div className="workflow-body">{children}<a href="#akses" className="workflow-link">Kembali ke workspace</a></div>
      </section>
    </main>
  )
}

function ProofConfirmation({ purpose, token }: { purpose: Purpose; token: string }) {
  const queryClient = useQueryClient()
  const [accepted, setAccepted] = useState(false)
  const [gravatarOptIn, setGravatarOptIn] = useState(false)
  const proof = useQuery({
    queryKey: ['proof', purpose, token], queryFn: () => api<Proof>('/proofs/inspect', { purpose, token }),
    retry: false, refetchOnWindowFocus: false, gcTime: 0,
  })
  const confirm = useMutation({
    mutationFn: () => api<Confirmed>('/proofs/confirm', {
      purpose, token, accepted, notice_version: proof.data?.notice_version, gravatar_opt_in: gravatarOptIn,
    }),
    onSuccess: async () => {
      window.history.replaceState(null, '', window.location.pathname)
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['session'] }),
        queryClient.invalidateQueries({ queryKey: ['subjects'] }),
      ])
    },
  })
  const title = proofTitles[purpose]
  if (confirm.data) {
    return (
      <ConfirmationPage title={title}>
        <p role="status">{confirm.data.status === 'SIGNED_IN' ? 'Anda sudah masuk.' : consentLabels[confirm.data.status]}</p>
        {confirm.data.withdrawal_link && <a className="workflow-link" href={confirm.data.withdrawal_link}>Simpan tautan untuk menarik persetujuan</a>}
      </ConfirmationPage>
    )
  }
  return (
    <ConfirmationPage title={title}>
      {proof.isPending && <p role="status">Memeriksa tautan…</p>}
      <ErrorMessage error={proof.error} />
      {proof.data && (
        <form className="workflow-form" onSubmit={(event) => { event.preventDefault(); confirm.mutate() }}>
          {purpose === 'grant' && <>
            <h2>{proof.data.subject_name}</h2>
            {proof.data.subject_handle && <p>Handle yang diajukan: <span className="mono">{proof.data.subject_handle}</span></p>}
            <p>Operator {proof.data.operator_email} meminta izin untuk memahami jejak digital Anda, merangkum aktivitas publik, dan menyusun laporan dengan sumber yang dapat diperiksa.</p>
            <p>Cakupan meliputi akun, bio, foto profil, unggahan, dan waktu unggahan yang tersedia untuk publik. Nama dan handle membantu mencari kandidat akun. Email digunakan untuk konfirmasi persetujuan.</p>
            <p>Anda dapat menolak dengan menutup halaman. Setelah menyetujui, simpan tautan penarikan. Penarikan dikonfirmasi lewat email dan menghentikan pemrosesan baru.</p>
            <p className="mono">Versi {proof.data.notice_version}</p>
            <label className="workflow-checkbox"><input type="checkbox" name="accepted" checked={accepted} onChange={(event) => setAccepted(event.target.checked)} required /> Saya sudah membaca pemberitahuan ini dan menyetujui pemrosesan dalam cakupan tersebut.</label>
            {proof.data.gravatar_available && (
              <label className="workflow-checkbox"><input type="checkbox" name="gravatar_opt_in" checked={gravatarOptIn} onChange={(event) => setGravatarOptIn(event.target.checked)} /> Opsional: Saya mengizinkan MARGONO mengirim hash SHA-256 dari email saya ke Gravatar untuk memeriksa avatar publik.</label>
            )}
          </>}
          {purpose === 'withdraw' && <p>Tarik persetujuan aktif untuk {proof.data.subject_name}. Status persetujuan akan berubah setelah Anda mengonfirmasi.</p>}
          {purpose === 'login' && <p>Gunakan tautan ini untuk membuka sesi MARGONO di browser ini.</p>}
          <button className="button primary" disabled={confirm.isPending || (purpose === 'grant' && !accepted)}>
            {purpose === 'grant' ? 'Konfirmasi persetujuan' : purpose === 'withdraw' ? 'Tarik persetujuan' : 'Konfirmasi masuk'}
          </button>
          <ErrorMessage error={confirm.error} />
        </form>
      )}
    </ConfirmationPage>
  )
}

function WithdrawalRequest({ subjectId }: { subjectId: string }) {
  const request = useMutation({ mutationFn: () => api<Delivery>(`/subjects/${subjectId}/withdraw`, {}) })
  return (
    <ConfirmationPage title="Tarik persetujuan">
      <p>Minta tautan sekali pakai ke email subjek untuk mengonfirmasi penarikan.</p>
      <button className="button primary" disabled={request.isPending} onClick={() => request.mutate()}>Minta tautan penarikan</button>
      <DeliveryResult data={request.data} description="Buka halaman penarikan" />
      <ErrorMessage error={request.error} />
    </ConfirmationPage>
  )
}

export function WorkspaceRoute({ children }: { children: ReactNode }) {
  const [hash, setHash] = useState(window.location.hash)
  useEffect(() => {
    function updateHash() { setHash(window.location.hash) }
    window.addEventListener('hashchange', updateHash)
    return () => window.removeEventListener('hashchange', updateHash)
  }, [])
  const proof = /^#konfirmasi\/(login|grant|withdraw)\/([\w-]{43})$/.exec(hash)
  if (proof?.[1] && proof[2]) return <ProofConfirmation key={hash} purpose={proof[1] as Purpose} token={proof[2]} />
  const withdrawal = /^#tarik\/([0-9a-f-]{36})$/.exec(hash)
  if (withdrawal?.[1]) return <WithdrawalRequest key={hash} subjectId={withdrawal[1]} />
  if (hash.startsWith('#konfirmasi/') || hash.startsWith('#tarik/')) {
    return <ConfirmationPage title="Tautan tidak valid"><p role="alert">Minta tautan baru untuk melanjutkan.</p></ConfirmationPage>
  }
  return children
}
