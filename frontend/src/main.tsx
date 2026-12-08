import { StrictMode, useRef, useState, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import {
  Activity, ArrowDown, ArrowUpRight, BadgeCheck, CalendarDays, ChevronDown, Clock3, FileText,
  Fingerprint, FolderHeart, Globe, Link2, Radar, ShieldCheck, X,
} from 'lucide-react'
import '@fontsource-variable/inter'
import '@fontsource-variable/jetbrains-mono'
import { accounts, activity, days, postCount, statuses, topics, type Status } from './fixtures'
import { ConsentWorkspace, WorkspaceRoute, type RadarSubject } from './consent'
import { RadarResults } from './radar'
import './styles.css'

const sections = [
  { id: 'radar', label: 'Radar Akun', Icon: Radar },
  { id: 'consistency', label: 'Jejak Konsisten', Icon: Link2 },
  { id: 'activity', label: 'Jam Hidup Digital', Icon: CalendarDays },
  { id: 'interests', label: 'Interest Cloud', Icon: FolderHeart },
  { id: 'passport', label: 'Passport Ringkas', Icon: FileText },
] as const

function Brand() {
  return <><span className="brand-icon"><Fingerprint size={22} /></span><span>MARGONO<span className="brand-dot">.</span></span></>
}

function Card({ id, children, aside, className = '' }: {
  id: typeof sections[number]['id']; children: ReactNode; aside?: ReactNode; className?: string
}) {
  const section = sections.find((item) => item.id === id)!
  return (
    <section id={id} className={`panel ${className}`} aria-labelledby={`${id}-title`}>
      <div className="panel-heading">
        <span className="panel-icon"><section.Icon size={18} /></span>
        <h2 id={`${id}-title`}>{section.label}</h2>
        {aside && <span className="panel-aside">{aside}</span>}
      </div>
      {children}
    </section>
  )
}

function AccountRadar() {
  const [filter, setFilter] = useState<Status | 'ALL'>('ALL')
  const [descending, setDescending] = useState(true)
  const results = accounts
    .filter((account) => filter === 'ALL' || account.status === filter)
    .sort((left, right) => descending ? right.score - left.score : left.score - right.score)

  return (
    <Card id="radar" aside={
      <label className="select">
        <span className="sr-only">Filter status</span>
        <select value={filter} onChange={(event) => setFilter(event.target.value as Status | 'ALL')}>
          <option value="ALL">Semua status</option>
          {Object.entries(statuses).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
        <ChevronDown size={14} aria-hidden />
      </label>
    }>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th scope="col">Platform</th>
              <th scope="col">Handle</th>
              <th scope="col" aria-sort={descending ? 'descending' : 'ascending'}>
                <button type="button" onClick={() => setDescending(!descending)} className="sort-button">
                  Kemiripan <ArrowDown size={13} className={descending ? '' : 'rotate-180'} aria-hidden />
                </button>
              </th>
              <th scope="col">Status</th>
            </tr>
          </thead>
          <tbody>
            {results.map((account) => (
              <tr key={account.platform}>
                <th scope="row"><span className={`network network-${account.color}`}>{account.icon}</span>{account.platform}</th>
                <td className="handle">{account.handle}</td>
                <td className="score">{account.score}%</td>
                <td><span className={`status ${account.status.toLowerCase()}`}>{statuses[account.status]}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  )
}

function Consistency() {
  return (
    <Card id="consistency" aside={<span className="mono panel-note">CONTOH PASANGAN</span>}>
      <div className="account-pair">
        <div><span className="network network-pink">IG</span><span><strong>Instagram</strong><small>@nadira.r</small></span></div>
        <Link2 size={18} className="pair-link" />
        <div><span className="network network-purple">GH</span><span><strong>GitHub</strong><small>@nadirar</small></span></div>
      </div>
      <dl className="signals">
        <div><dt>Bio publik</dt><dd>2 frasa mirip</dd></div>
        <div><dt>Hash avatar</dt><dd className="muted">Belum tersedia</dd></div>
        <div><dt>Pola username</dt><dd>Mirip</dd></div>
        <div><dt>Tautan silang</dt><dd>1 tautan publik</dd></div>
      </dl>
    </Card>
  )
}

function ActivityHeatmap() {
  const [selected, setSelected] = useState({ day: 0, hour: 20, count: 12 })
  return (
    <Card id="activity" aside={<span className="mono panel-note">WIB · UTC+7</span>}>
      <div className="activity-content">
        <div className="activity-grid" aria-label="Heatmap posting publik sintetis per hari dan jam">
          <div className="activity-labels" aria-hidden="true">
            <span />
            {Array.from({ length: 24 }, (_, hour) => <span key={hour}>{hour % 6 === 0 ? String(hour).padStart(2, '0') : ''}</span>)}
          </div>
          {activity.map((counts, day) => (
            <div className="activity-row" key={days[day]}>
              <span className="day">{days[day]}</span>
              {counts.map((count, hour) => {
                const level = count >= 8 ? 4 : count >= 5 ? 3 : count >= 3 ? 2 : count > 0 ? 1 : 0
                const label = `${days[day]}, ${String(hour).padStart(2, '0')}.00 WIB, ${count} posting`
                return <button key={hour} type="button" tabIndex={count ? 0 : -1} title={label} aria-label={label} className={`heat level-${level}`} onClick={() => setSelected({ day, hour, count })} />
              })}
            </div>
          ))}
        </div>
        <div className="heat-footer">
          <span aria-live="polite">{days[selected.day]} {String(selected.hour).padStart(2, '0')}.00 WIB <strong>· {selected.count} posting</strong></span>
          <span className="heat-key">Rendah {Array.from({ length: 5 }, (_, level) => <i key={level} className={`heat level-${level}`} />)} Tinggi</span>
        </div>
      </div>
    </Card>
  )
}

function Interests() {
  const [selected, setSelected] = useState<string>('Teknologi')
  return (
    <Card id="interests" aside={<span className="mono panel-note">KAMUS V1 · DEMO</span>}>
      <div className="interests">
        <div className="word-cloud" aria-label="Word cloud topik sintetis">
          {topics.map((topic) => (
            <button type="button" key={topic.label} aria-pressed={selected === topic.label} onClick={() => setSelected(topic.label)}
              style={{ color: topic.color, fontSize: `clamp(.9rem, ${topic.weight / 30}vw, ${topic.weight / 30}rem)` }}>
              {topic.label}
            </button>
          ))}
        </div>
        <ul className="topic-list">
          {topics.map((topic) => (
            <li key={topic.label} className={selected === topic.label ? 'topic-active' : ''}>
              <span>{topic.label}</span><strong>{topic.weight}</strong>
              <span className="bar" aria-label={`Bobot ${topic.weight} dari 100`}>
                <i style={{ width: `${topic.weight}%`, backgroundColor: topic.color }} />
              </span>
            </li>
          ))}
        </ul>
      </div>
    </Card>
  )
}

function PassportSheet() {
  const verified = accounts.filter((account) => account.status === 'CONFIRMED')
  return (
    <div className="passport">
      <div className="passport-person"><span className="avatar" aria-label="Placeholder foto profil">NR</span><div><span>SUBJEK DEMO</span><strong>Nadira Rahma</strong></div></div>
      <div className="passport-detail"><span>Akun terverifikasi</span><strong>{verified.map((account) => account.platform).join(' · ')}</strong></div>
      <div className="passport-detail"><span>Aktivitas publik</span><strong>{postCount} posting · 20.00 WIB</strong></div>
      <div className="passport-detail"><span>Minat utama</span><strong>Teknologi · Desain</strong></div>
      <p>Contoh sintetis. Temuan publik dan skor kemiripan memerlukan verifikasi manual.</p>
    </div>
  )
}

function App() {
  const passport = useRef<HTMLDialogElement>(null)
  const [radarSubject, setRadarSubject] = useState<RadarSubject | null>(null)
  return (
    <>
      <div className="splash" aria-hidden="true">
        <div className="brand"><Brand /></div>
        <p>Monitoring &amp; Analisis Riset Jejak Online Network Observer</p>
      </div>
      <div className="shell">
        <aside className="sidebar">
          <a className="brand" href="#ringkasan" aria-label="MARGONO, ringkasan"><Brand /></a>
          <nav aria-label="Fitur MARGONO">
            <a className="nav-home" href="#ringkasan"><Activity size={17} /> Ringkasan</a>
            <a href="#akses"><ShieldCheck size={17} /> Subjek &amp; consent</a>
            {sections.map(({ id, label, Icon }) => <a key={id} href={`#${id}`}><Icon size={17} /> {label}</a>)}
          </nav>
          <div className="sidebar-footer"><ShieldCheck size={19} /><div><strong>Riset berbasis konsen</strong><span>Data publik · Mode demo</span></div></div>
        </aside>
        <main id="ringkasan">
          <header className="topbar"><span><Globe size={16} /> Workspace <span aria-hidden="true">/</span> Ringkasan</span><span className="demo">[DEMO]</span></header>
          <div className="content">
            <header className="hero">
              <div className="hero-copy">
                <p className="eyebrow">MONITORING &amp; ANALISIS RISET JEJAK ONLINE NETWORK OBSERVER</p>
                <h1>Ringkasan jejak digital<span>.</span></h1>
                <p>Lacak jejak digital, pahami kecenderungan sosial.</p>
              </div>
              <div className="radar-art" aria-hidden="true"><i /><i /><i /><b /><em /><span /></div>
            </header>
            <ConsentWorkspace onRadar={(subject) => {
              setRadarSubject(subject)
              window.location.hash = 'radar'
            }} onLogout={() => setRadarSubject(null)} />
            <div className="overview">
              <div className="subject"><span className="avatar">NR</span><span><small>Subjek sintetis</small><strong>Nadira Rahma</strong></span></div>
              <div className="stat"><Radar size={17} /><span><small>Kandidat akun</small><strong>{accounts.length}</strong></span></div>
              <div className="stat"><BadgeCheck size={17} /><span><small>Terverifikasi</small><strong>{accounts.filter((account) => account.status === 'CONFIRMED').length}</strong></span></div>
              <div className="stat"><Clock3 size={17} /><span><small>Posting publik</small><strong>{postCount}</strong></span></div>
            </div>
            <div className="dashboard">
              {radarSubject ? (
                <Card id="radar"><RadarResults key={radarSubject.id} subject={radarSubject} onClose={() => setRadarSubject(null)} /></Card>
              ) : <AccountRadar />}
              <Consistency />
              <ActivityHeatmap />
              <Interests />
              <Card id="passport" aside={<button type="button" className="button ghost" onClick={() => passport.current?.showModal()}>Buka pratinjau <ArrowUpRight size={15} /></button>}>
                <PassportSheet />
              </Card>
            </div>
          </div>
        </main>
      </div>
      <dialog ref={passport} aria-labelledby="passport-modal-title">
        <div className="dialog-header">
          <h2 id="passport-modal-title">Nadira Rahma · Passport Ringkas</h2>
          <button className="button ghost" type="button" aria-label="Tutup pratinjau" onClick={() => passport.current?.close()}><X size={18} /></button>
        </div>
        <div className="dialog-copy">
          <span className="demo">[DEMO]</span>
          <PassportSheet />
          <p>Provenance contoh berasal dari bio publik (Instagram, GitHub) dan timestamp posting publik (WIB). Ekspor PDF/XLSX dijadwalkan pada Tahap 6.</p>
        </div>
      </dialog>
    </>
  )
}

const queryClient = new QueryClient()
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <WorkspaceRoute><App /></WorkspaceRoute>
    </QueryClientProvider>
  </StrictMode>,
)
