import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, type RadarSubject } from './consent'
import { statuses, type Status } from './fixtures'

type Scan = {
  id: string
  status: 'RUNNING' | 'COMPLETED' | 'FAILED' | 'CANCELLED'
  checked_count: number
  uncertain_count: number
  failure_reason: string | null
}
type Finding = {
  id: string
  platform_name: string
  identifier: string
  profile_url: string | null
  handle_similarity: number | null
  status: Status
  candidate_source: string | null
  detection_reason: string | null
  observed_at: string | null
}
type RadarResult = { scan: Scan | null; findings: Finding[]; consent_active: boolean }

const labels = {
  RUNNING: 'Pemindaian berjalan',
  COMPLETED: 'Pemindaian selesai',
  FAILED: 'Pemindaian gagal',
  CANCELLED: 'Pemindaian dihentikan',
}
const sources: Record<string, string> = {
  submitted: 'Handle yang diberikan', name_joined: 'Nama digabung', name_dotted: 'Nama dipisah titik',
  gravatar_opt_in: 'Pilihan Gravatar dari subjek',
}
const reasons: Record<string, string> = {
  profile_metadata: 'Metadata profil dan URL cocok',
  gravatar_image: 'Respons menampilkan format gambar avatar',
}
const failures: Record<string, string> = {
  consent_inactive: 'Persetujuan untuk pemindaian ini sudah tidak aktif.',
  interrupted: 'Proses sebelumnya terputus. Mulai pemindaian baru.',
  deadline: 'Pemindaian melebihi batas waktu. Coba lagi.',
  scan_error: 'Terjadi kesalahan saat memproses hasil. Coba lagi.',
}

export function RadarResults({ subject, onClose }: { subject: RadarSubject; onClose: () => void }) {
  const key = ['radar', subject.id]
  const path = `/subjects/${subject.id}`
  const client = useQueryClient()
  const result = useQuery({
    queryKey: key,
    queryFn: () => api<RadarResult>(`${path}/radar`),
    retry: false,
    refetchInterval: (query) => {
      if (query.state.data?.scan?.status === 'RUNNING') return 1000
      return query.state.data?.consent_active ? 10_000 : false
    },
  })
  const run = useMutation({
    mutationFn: () => api<Scan>(`${path}/scans`, {}),
    onSuccess: (scan) => {
      client.setQueryData<RadarResult>(key, (current) => current && { ...current, scan })
      void client.invalidateQueries({ queryKey: key })
    },
    onError: () => client.invalidateQueries({ queryKey: key }),
  })
  const data = result.data
  const scan = data?.scan
  const findings = [...(data?.findings ?? [])].sort((a, b) => (b.handle_similarity ?? -1) - (a.handle_similarity ?? -1))
  return (
    <div className="radar-results workflow">
      <div className="workflow-operator">
        <strong>{subject.name}</strong>
        <button type="button" className="button ghost" onClick={onClose}>Tutup hasil subjek</button>
      </div>
      <button className="button primary" type="button" disabled={result.isError || !data?.consent_active || scan?.status === 'RUNNING' || run.isPending}
        onClick={() => run.mutate()}>Cari kandidat akun</button>
      {result.isPending && <p role="status">Memuat Radar Akun…</p>}
      {result.isError && <p className="workflow-error" role="alert">{result.error.message}</p>}
      {run.isError && <p className="workflow-error" role="alert">{run.error.message}</p>}
      {data && !data.consent_active && <p>Persetujuan aktif diperlukan untuk melihat hasil atau memulai scan.</p>}
      {scan && <p role="status">{labels[scan.status]}{scan.status === 'COMPLETED' && (
        <> · {scan.checked_count} diperiksa · {scan.uncertain_count} tidak dapat disimpulkan</>
      )}{scan.failure_reason && failures[scan.failure_reason] && <> · {failures[scan.failure_reason]}</>}</p>}
      {data?.consent_active && findings.length === 0 && scan?.status === 'COMPLETED' && <p>Belum ada kandidat yang didukung bukti profil.</p>}
      {data?.consent_active && !result.isError && findings.length > 0 && <>
        <p>Skor kemiripan membantu verifikasi manual.</p>
        <div className="table-wrap">
          <table>
            <thead><tr><th scope="col">Platform</th><th scope="col">Handle</th><th scope="col">Kemiripan</th><th scope="col">Status</th></tr></thead>
            <tbody>{findings.map((finding) => (
              <tr key={finding.id}>
                <th scope="row">{finding.platform_name}</th>
                <td className="handle">{finding.profile_url ? (
                  <a className="workflow-link" href={finding.profile_url} target="_blank" rel="noreferrer">{finding.identifier}</a>
                ) : finding.identifier}</td>
                <td className="score">{finding.handle_similarity === null ? '—' : `${Math.round(finding.handle_similarity * 100)}%`}</td>
                <td>
                  <span className={`status ${finding.status.toLowerCase()}`}>{statuses[finding.status]}</span>
                  {finding.observed_at && <details className="radar-evidence">
                    <summary>Bukti</summary>
                    <p>{sources[finding.candidate_source ?? '']}</p>
                    <p>{reasons[finding.detection_reason ?? '']}</p>
                    <time dateTime={finding.observed_at}>{new Date(finding.observed_at).toLocaleString('id-ID')}</time>
                  </details>}
                </td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      </>}
    </div>
  )
}
