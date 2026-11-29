import { useEffect, useRef, useState } from 'react'
import './landing.css'

const scenarios = ['Pay today', 'Wait for payday']
const beforePurchase = [860, 820, 600, 540, 700, 1180, 1030]
const days = ['Today', 'Day 3', 'Day 7', 'Day 10', 'Day 12', 'Payday', 'Day 20']
const reserve = 300
const money = (value: number) => '$' + value.toLocaleString('en-US')

function ForecastCanvas({ values, day }: { values: number[]; day: number }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const scene = useRef<import('./forecastScene').ForecastScene | null>(null)
  const current = useRef({ values, day })
  const [fallback, setFallback] = useState(false)

  useEffect(() => {
    const node = canvas.current
    if (!node) return
    let cancelled = false
    const onLost = (event: Event) => { event.preventDefault(); setFallback(true) }
    node.addEventListener('webglcontextlost', onLost)
    void import('./forecastScene').then(({ mountForecastScene }) => {
      if (cancelled) return
      scene.current = mountForecastScene(node)
      scene.current.update(current.current.values, current.current.day)
    }).catch(() => { if (!cancelled) setFallback(true) })
    return () => {
      cancelled = true
      node.removeEventListener('webglcontextlost', onLost)
      scene.current?.dispose()
      scene.current = null
    }
  }, [])

  useEffect(() => {
    current.current = { values, day }
    scene.current?.update(values, day)
  }, [values, day])

  return <div className="hero-plot" aria-hidden="true">
    {fallback && <div className="plot-bars">{values.map((value, index) => <i key={index} data-active={index === day} data-low={value < reserve} style={{ height: Math.max(2, value / 12) + '%' }} />)}</div>}
    <canvas ref={canvas} hidden={fallback} />
  </div>
}

export default function Landing({ onAuth }: { onAuth: (mode: 'login' | 'register') => void }) {
  const [scenario, setScenario] = useState(0)
  const [day, setDay] = useState(3)
  const [price, setPrice] = useState(400)
  const values = beforePurchase.map((value, index) => value - (scenario === 0 || index >= 5 ? price : 0))
  const safe = Math.min(...values) >= reserve
  const detail = safe ? 'The balance meets the reserve at every checkpoint.' : 'At least one balance dips below the reserve.'
  return <div className="landing">
    <header className="landing-nav">
      <a className="landing-brand" href="#home"><span aria-hidden="true">/</span> Buy or Wait</a>
      <nav aria-label="Product"><a href="#demo">Demo</a><a href="#how">How it works</a><a href="#faq">FAQ</a></nav>
      <button className="landing-button outline" onClick={() => onAuth('login')}>Sign in</button>
    </header>
    <main id="home">
      <section className="landing-hero landing-wrap">
        <div className="landing-copy">
          <p className="landing-kicker">AI purchase planning</p>
          <h1>Buy now?<br /><em>Know what comes after.</em></h1>
          <p className="landing-intro">See how a purchase fits around your bills, payday, and the cash you want to keep. Compare timing before you commit.</p>
          <div className="landing-actions">
            <button className="landing-button" onClick={() => onAuth('register')}>Start planning</button>
            <a className="landing-button outline" href="#demo">Explore a scenario</a>
          </div>
          <p className="landing-caption">Enter your own numbers. No bank connection required.</p>
        </div>
        <div className="landing-demo" id="demo">
          <div className="demo-header"><div><p className="landing-kicker">Interactive example</p><h2>A {money(price)} laptop upgrade</h2></div><span className="demo-tag">Sample data</span></div>
          <div className="demo-controls" aria-label="Payment timing">
            {scenarios.map((item, index) => <button key={item} aria-pressed={scenario === index} onClick={() => setScenario(index)}>{item}</button>)}
          </div>
          <div className="plot-legend"><span>Projected cash</span><span>$300 reserve</span></div>
          <ForecastCanvas values={values} day={day} />
          <label className="demo-range">Purchase price <input type="range" min="100" max="900" step="25" value={price} onChange={e => setPrice(Number(e.target.value))} aria-valuetext={money(price)} /></label>
          <label className="demo-range">Explore the timeline <input type="range" min="0" max="6" value={day} onChange={e => setDay(Number(e.target.value))} aria-valuetext={days[day]} /></label>
          <div className="demo-summary" aria-live="polite"><div><strong>{money(values[day])}</strong><small>{days[day]} projected balance</small></div><p><strong>{safe ? 'Reserve stays intact' : 'Falls below reserve'}</strong><small>{detail}</small></p></div>
        </div>
      </section>
      <section className="landing-section landing-wrap" id="how">
        <p className="landing-kicker">How it works</p><h2>A plan grounded in your cash flow.</h2>
        <div className="landing-steps">
          <article><h3>Add your commitments</h3><p>Record your current balance, confirmed pay, upcoming bills, and essential spending. Set the reserve you want to keep.</p></article>
          <article><h3>Compare purchase timing</h3><p>Enter a price and deadline. The planner checks when a full payment fits and identifies gaps in the information you supplied.</p></article>
          <article><h3>Review the assumptions</h3><p>Read the explanation and revisit saved forecasts when your balance, pay date, or expenses change.</p></article>
        </div>
      </section>
      <section className="landing-section landing-wrap landing-faq" id="faq">
        <div><p className="landing-kicker">FAQ</p><h2>Before you start.</h2></div>
        <div>
          <details><summary>Does Buy or Wait make payments?</summary><p>It helps you plan. You make the purchase separately.</p></details>
          <details><summary>What if I’m missing a bill or pay date?</summary><p>Confirm your expected expenses before evaluating a plan. If an essential figure is unknown, add it once you can verify it.</p></details>
          <details><summary>What does the forecast cover?</summary><p>It checks a full payment against the financial records you supply over a 90-day window. Recheck after any change to your finances.</p></details>
        </div>
      </section>
      <section className="landing-section landing-wrap landing-end"><h2>Give your next purchase a date.</h2><button className="landing-button" onClick={() => onAuth('register')}>Create an account</button></section>
    </main>
    <footer className="landing-wrap landing-footer"><a href="#home">Buy or Wait</a><span>Purchase planning and cash-flow forecasts</span></footer>
  </div>
}
