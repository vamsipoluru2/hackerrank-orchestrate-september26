import {
  BoxGeometry, BufferGeometry, Color, Group, LineBasicMaterial, LineSegments,
  Mesh, MeshBasicMaterial, OrthographicCamera, Scene, Vector3, WebGLRenderer,
} from 'three'

export type ForecastScene = {
  update: (values: number[], activeIndex: number) => void
  dispose: () => void
}

export function mountForecastScene(canvas: HTMLCanvasElement): ForecastScene {
  const renderer = new WebGLRenderer({ canvas, alpha: true, antialias: true })
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
  const scene = new Scene()
  const chart = new Group()
  chart.rotation.set(-0.1, -0.12, 0)
  scene.add(chart)
  const camera = new OrthographicCamera()
  camera.position.set(0, 0, 10)
  const color = {
    grid: new Color('#3d4d52'),
    reserve: new Color('#c99a5d'),
    positive: new Color('#60c99d'),
    shortfall: new Color('#e98676'),
    active: new Color('#e1fff1'),
  }
  const position = (index: number) => index * 1.03 - 3.09
  const height = (value: number) => value * 0.00195 - 0.82
  const gridPoints = [0, 250, 500, 750, 1000].flatMap(value => [
    new Vector3(-3.55, height(value), -0.5),
    new Vector3(3.55, height(value), -0.5),
  ])
  const grid = new LineSegments(new BufferGeometry().setFromPoints(gridPoints), new LineBasicMaterial({ color: color.grid }))
  const reserve = new LineSegments(new BufferGeometry().setFromPoints([
    new Vector3(-3.55, height(300), 0.46), new Vector3(3.55, height(300), 0.46),
  ]), new LineBasicMaterial({ color: color.reserve }))
  chart.add(grid, reserve)

  const geometry = new BoxGeometry(0.56, 1, 0.56)
  const bars = Array.from({ length: 7 }, (_, index) => {
    const bar = new Mesh(geometry, new MeshBasicMaterial())
    bar.position.x = position(index)
    chart.add(bar)
    return bar
  })

  function draw() {
    const { clientWidth, clientHeight } = canvas
    if (clientWidth === 0 || clientHeight === 0) return
    const halfWidth = Math.max(3.95, clientWidth / clientHeight * 1.65)
    const halfHeight = halfWidth * clientHeight / clientWidth
    camera.left = -halfWidth
    camera.right = halfWidth
    camera.top = halfHeight
    camera.bottom = -halfHeight
    camera.updateProjectionMatrix()
    renderer.setSize(clientWidth, clientHeight, false)
    renderer.render(scene, camera)
  }

  const observer = new ResizeObserver(draw)
  observer.observe(canvas)

  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)')
  let frame = 0

  return {
    update(values, activeIndex) {
      cancelAnimationFrame(frame)
      const previous = bars.map(bar => bar.scale.y)
      const targets = values.map(value => Math.max(.025, Math.abs(height(value) - height(0))))
      const start = performance.now()
      for (const [index, bar] of bars.entries()) {
        bar.material.color.copy(index === activeIndex ? color.active : values[index] < 300 ? color.shortfall : color.positive)
      }
      function animate(now: number) {
        const progress = reduceMotion.matches ? 1 : Math.min(1, (now - start) / 180)
        for (const [index, bar] of bars.entries()) {
          const size = previous[index] + (targets[index] - previous[index]) * progress
          bar.scale.y = size
          bar.position.y = height(0) + (values[index] < 0 ? -size : size) / 2
        }
        draw()
        if (progress < 1) frame = requestAnimationFrame(animate)
      }
      animate(start)
    },
    dispose() {
      cancelAnimationFrame(frame)
      observer.disconnect()
      geometry.dispose()
      bars.forEach(bar => bar.material.dispose())
      for (const line of [grid, reserve]) {
        line.geometry.dispose()
        line.material.dispose()
      }
      renderer.dispose()
    },
  }
}
