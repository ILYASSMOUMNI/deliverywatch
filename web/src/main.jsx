import React, { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Activity, ArrowDownWideNarrow, CalendarDays, CircleAlert, ClipboardCheck, GitCompareArrows,
  Layers3, LayoutGrid, LogOut, PackageCheck, Radio, Search, Send, X,
} from 'lucide-react'
import './styles.css'

const sources = { olist: 'Olist held-out history', operations: 'Olist later batch', fixture: 'Fictional fixtures' }
const features = {
  approval_weekday: 'Approval weekday', days_to_promise: 'Days to promise', item_count: 'Basket size',
  basket_value: 'Basket value', freight_value: 'Freight charge', customer_state: 'Destination state',
}
const percent = score => score == null ? 'Unscored' : new Intl.NumberFormat('en', {
  style: 'percent', maximumFractionDigits: 1,
}).format(score)
const formatDate = value => new Date(value.length === 10 ? value + 'T12:00:00' : value)
  .toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
const encoded = value => encodeURIComponent(value)

function Brand() {
  return <div className="brand"><span className="brand-icon"><Layers3 size={22} /></span>
    <div><strong>DeliveryWatch</strong><small>CONTROL TOWER</small></div></div>
}

async function request(path, token, options = {}) {
  const response = await fetch('/api/' + path, {
    ...options, headers: {
      ...(token ? { Authorization: 'Bearer ' + token } : {}),
      ...(options.body ? { 'Content-Type': 'application/json' } : {}),
    },
  })
  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    throw new Error(typeof error.detail === 'string' ? error.detail : 'Request failed (' + response.status + ')')
  }
  return response.json()
}

function Login({ onLogin }) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function signIn(event) {
    event.preventDefault()
    const body = Object.fromEntries(new FormData(event.currentTarget))
    setBusy(true)
    setError('')
    try {
      const session = await request('login', null, { method: 'POST', body: JSON.stringify(body) })
      if (session.role !== 'staff') throw new Error('Sign in with a staff account.')
      onLogin(session)
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }
  return <main className="login">
    <section className="login-intro"><Brand /><div className="login-title">
      <span className="eyebrow">DEMO RETAIL OPERATIONS</span>
      <h1>Delivery control tower</h1><p>Review orders at risk of missing their promise and keep customers updated.</p>
    </div></section>
    <section className="login-main">
      <form className="sign-in" onSubmit={signIn}>
        <h2>Staff sign in</h2>
        <label>Login<input required name="email" autoCapitalize="none" autoComplete="username" /></label>
        <label>Password<input required name="password" type="password" autoComplete="current-password" /></label>
        {error && <p role="alert" className="error">{error}</p>}
        <button className="primary" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
      </form>
    </section>
  </main>
}

function QueueTable({ rows, open, reveal = false }) {
  if (!rows.length) return <div className="empty">No orders in this queue.</div>
  return <div className="table-scroll"><table>
    <thead><tr><th scope="col">Order</th><th scope="col">Promised</th><th scope="col">Days left</th>
      <th scope="col">Risk score</th>{reveal && <th scope="col">Outcome</th>}</tr></thead>
    <tbody>{rows.map(row => <tr key={row.order_id}>
      <td><button className="text-button" onClick={() => open(row.order_id)}>{row.order_id}</button></td>
      <td>{formatDate(row.promised_at)}</td><td>{row.days_to_promise}</td>
      <td><span className={'risk ' + (row.score == null ? 'neutral' : row.score >= .35 ? 'high' : 'normal')}>
        {percent(row.score)}</span></td>
      {reveal && <td>{row.late == null ? 'Unresolved' : row.late ? 'Late' : 'On time'}</td>}
    </tr>)}</tbody>
  </table></div>
}

function Details({ id, token, close }) {
  const [order, setOrder] = useState(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [note, setNote] = useState('')
  const [update, setUpdate] = useState('')
  const [saving, setSaving] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    request('staff/orders/' + encoded(id), token, { signal: controller.signal }).then(setOrder)
      .catch(failure => { if (failure.name !== 'AbortError') setError(failure.message) })
    const onKey = event => { if (event.key === 'Escape') close() }
    window.addEventListener('keydown', onKey)
    return () => { controller.abort(); window.removeEventListener('keydown', onKey) }
  }, [id, token])
  async function save(event, kind, message, clear) {
    event.preventDefault()
    setError('')
    setNotice('')
    setSaving(true)
    try {
      const activity = await request('staff/orders/' + encoded(id) + '/' + kind, token, {
        method: 'POST', body: JSON.stringify({ message }),
      })
      setOrder(current => ({ ...current, activity: [...current.activity, activity] }))
      clear('')
      setNotice(kind === 'review' ? 'Internal review saved.' : 'Published to the customer timeline.')
    } catch (failure) {
      setError(failure.message)
    } finally { setSaving(false) }
  }
  return <div className="drawer-backdrop" onClick={close}>
    <aside className="drawer" role="dialog" aria-modal="true" aria-labelledby="order-title" onClick={e => e.stopPropagation()}>
      <header><div><span className="eyebrow">ORDER REVIEW</span><h2 id="order-title">{id}</h2></div>
        <button className="icon-button" onClick={close} aria-label="Close order" autoFocus><X size={22} /></button>
      </header>
      {error && <p role="alert" className="error">{error}</p>}
      {notice && <p role="status" className="notice">{notice}</p>}
      {order ? <>
        <div className="drawer-metrics"><div><small>Risk score</small><strong>{percent(order.score)}</strong></div>
          <div><small>Model version</small><strong>{order.model_version ? 'v' + order.model_version : '—'}</strong></div>
          <div><small>Promised</small><strong>{formatDate(order.promised_at)}</strong></div></div>
        <section><h3>Risk explanation</h3>
          {order.explanation.length ? <>
            <p>Each row compares this score with the score after replacing one input with its reference value.</p>
            <ul className="explanation">{order.explanation.map(row => <li key={row.feature}>
              <div><strong>{features[row.feature]}</strong><small>{row.value ?? 'Missing'} compared with {row.reference ?? 'missing'}</small></div>
              <span>{row.delta >= 0 ? '+' : ''}{(row.delta * 100).toFixed(1)} pp</span></li>)}</ul>
          </> : <p>{order.score == null ? 'A registered champion is needed to explain risk.' : 'The recorded model explanation is unavailable.'}</p>}
        </section>
        <section><h3>Internal review</h3><form onSubmit={event => save(event, 'review', note, setNote)}>
          <label>Review action<textarea value={note} onChange={event => setNote(event.target.value)} required maxLength={1000} /></label>
          <button className="secondary" disabled={saving}><ClipboardCheck size={17} />Save review</button></form></section>
        <section><h3>Customer update</h3>
          <p>Published messages appear on the customer’s timeline. Demo actions are simulated.</p>
          <form onSubmit={event => save(event, 'update', update, setUpdate)}>
            <label>Message to customer<textarea value={update} onChange={event => setUpdate(event.target.value)} required maxLength={1000} /></label>
            <button className="primary" disabled={saving}><Send size={16} />Publish update</button>
          </form></section>
        {order.activity.length > 0 && <section><h3>Recorded activity</h3><ul className="activity">
          {order.activity.map((item, index) => <li key={index}><small>{item.kind} · {formatDate(item.created_at)}</small><p>{item.message}</p></li>)}
        </ul></section>}
      </> : !error && <p role="status">Loading order…</p>}
    </aside>
  </div>
}

function Dashboard({ session, onExit }) {
  const { token } = session
  const [view, setView] = useState('queue')
  const [days, setDays] = useState({})
  const [source, setSource] = useState('fixture')
  const [day, setDay] = useState('')
  const [budget, setBudget] = useState(20)
  const [queue, setQueue] = useState(null)
  const [selected, setSelected] = useState('')
  const [search, setSearch] = useState('')
  const [results, setResults] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    request('staff/days', token).then(data => {
      setDays(data)
      const initial = ['olist', 'fixture', 'operations'].find(key => data[key]?.length)
      if (initial) { setSource(initial); setDay(data[initial][0]) }
      else setLoading(false)
    }).catch(failure => { setError(failure.message); setLoading(false) })
  }, [token])

  useEffect(() => {
    if (!day || view === 'search' || !Number.isInteger(Number(budget)) ||
        Number(budget) < 1 || Number(budget) > 100) return
    const controller = new AbortController()
    const parameters = new URLSearchParams({ day, source, budget, reveal: view === 'replay' })
    setLoading(true)
    setQueue(null)
    setError('')
    request('staff/queue?' + parameters, token, { signal: controller.signal }).then(data => {
      setQueue(data); setLoading(false)
    }).catch(failure => {
      if (failure.name !== 'AbortError') { setError(failure.message); setLoading(false) }
    })
    return () => controller.abort()
  }, [token, day, source, budget, view])

  async function query(event) {
    event.preventDefault()
    setView('search')
    setError('')
    setResults(null)
    try {
      setResults(await request('staff/orders?q=' + encoded(search.trim()), token))
    } catch (failure) { setError(failure.message) }
  }
  const manager = view === 'replay' ? 'Queue replay' : view === 'search' ? 'Order search' : 'Review queue'
  const suggested = queue?.model_available ? queue.ml.orders : queue?.rule.orders || []
  const version = suggested[0]?.model_version
  return <div className="shell">
    <aside className="sidebar"><Brand />
      <nav aria-label="Staff navigation">
        {[[LayoutGrid, 'queue', 'Review queue'], [GitCompareArrows, 'replay', 'Queue replay']].map(([Icon, key, label]) =>
          <button key={key} className={view === key ? 'nav active' : 'nav'} onClick={() => setView(key)}>
            <Icon size={19} />{label}
          </button>)}
      </nav>
      <div className="side-bottom"><div className="side-context"><Radio size={17} />Fictional retailer demo</div>
        <button className="nav" onClick={onExit}><LogOut size={18} />Sign out</button></div>
    </aside>
    <main className="workspace">
      <header className="topbar"><span><Activity size={17} /> Delivery operations</span>
        <form className="search" onSubmit={query}><label className="sr-only" htmlFor="search">Search by order ID</label>
          <input id="search" value={search} onChange={event => setSearch(event.target.value)} placeholder="Search by order ID" />
          <button className="icon-button" aria-label="Search orders"><Search size={19} /></button></form></header>
      <div className="content">
        <header className="page-header"><div><h1>{manager}</h1><p>{view === 'replay' ?
          'Compare both rankings on the same approval day and review budget.' : view === 'search' ?
          'Open an order to review its delivery risk and activity.' : 'Prioritize approvals for staff review.'}</p></div>
          {view !== 'search' && <span className="source-pill"><span />{sources[source]}</span>}</header>
        {view !== 'search' && <section className="filters" aria-label="Queue filters">
          <label>Order source<select value={source} onChange={event => {
            setSource(event.target.value); setDay(days[event.target.value][0])
          }}>{Object.entries(sources).filter(([key]) => days[key]?.length).map(([key, label]) =>
            <option key={key} value={key}>{label}</option>)}</select></label>
          <label>Approval day<select value={day} onChange={event => setDay(event.target.value)}>
            {(days[source] || []).map(value => <option key={value} value={value}>{formatDate(value)}</option>)}</select></label>
          <label>Daily review capacity<input type="number" min="1" max="100" value={budget}
            onChange={event => setBudget(event.target.value)} onBlur={() => setBudget(Math.max(1, Math.min(100, Number(budget) || 20)))} /></label>
        </section>}
        {error && <p className="error" role="alert">{error}</p>}
        {view === 'search' ? <section className="panel"><QueueTable rows={results || []} open={setSelected} /></section> :
          loading ? <div className="empty" role="status">Loading orders…</div> :
          queue ? <>
            <div className="stats">
              <div className="stat"><CalendarDays size={19} /><div><small>Eligible approvals</small><strong>{queue.eligible}</strong></div></div>
              <div className="stat"><ClipboardCheck size={19} /><div><small>Review slots</small><strong>{Math.min(queue.eligible, queue.budget)} / {queue.budget}</strong></div></div>
              <div className="stat"><Layers3 size={19} /><div><small>Queue model</small><strong>{version ? 'Version ' + version : 'Unscored'}</strong></div></div>
            </div>
            {!queue.model_available && <p className="notice"><CircleAlert size={17} /> ML ranking is unavailable for this day. The promise-date rule is available.</p>}
            {view === 'replay' ? <div className="comparison">
              {['ml', 'rule'].map(method => <section className="panel" key={method}>
                <header className="panel-head"><div><h2>{method === 'ml' ? 'ML ranking' : 'Promise-date rule'}</h2>
                  <p>{method === 'ml' ? 'Highest recorded risk first' : 'Fewest days to promise first'}</p></div>
                  {queue[method].late_caught != null && <span className="count">{queue[method].late_caught} late caught</span>}
                </header>
                {queue[method].precision != null && <p className="queue-measures">
                  {percent(queue[method].precision)} precision
                  {queue[method].mean_lead_days != null &&
                    ' · ' + queue[method].mean_lead_days.toFixed(1) + ' days mean lead time'}
                </p>}
                <QueueTable rows={queue[method].orders} open={setSelected} reveal /></section>)}
            </div> : <section className="panel">
              <header className="panel-head"><div><h2>Orders to review</h2><p>{queue.model_available ? 'Ranked by recorded risk score' : 'Ranked by days to promise'}</p></div>
                <ArrowDownWideNarrow size={22} /></header>
              <QueueTable rows={suggested} open={setSelected} /></section>}
          </> : !error && <p className="empty"><PackageCheck size={20} /> No orders available.</p>}
      </div>
    </main>
    {selected && <Details key={selected} id={selected} token={token} close={() => setSelected('')} />}
  </div>
}

function App() {
  const [session, setSession] = useState(() => {
    try { return JSON.parse(sessionStorage.getItem('deliverywatch-staff')) } catch { return null }
  })
  function logIn(value) {
    sessionStorage.setItem('deliverywatch-staff', JSON.stringify(value))
    setSession(value)
  }
  function logOut() { sessionStorage.removeItem('deliverywatch-staff'); setSession(null) }
  return session ? <Dashboard session={session} onExit={logOut} /> : <Login onLogin={logIn} />
}

createRoot(document.getElementById('root')).render(<App />)
