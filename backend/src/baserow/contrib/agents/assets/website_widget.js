(function () {
  var config = __WIDGET_CONFIG__
  if (!config || document.getElementById(config.id)) {
    return
  }

  var CLOSE_MESSAGE = 'baserow-agent-chat:close'
  var chatOrigin = ''
  try {
    chatOrigin = new URL(config.chatUrl, window.location.href).origin
  } catch (e) {
    return
  }

  /** Builds the inline SVG icons from the fixed markup, without innerHTML. */
  var SVG_NS = 'http://www.w3.org/2000/svg'
  function svgIcon(pathData, strokeWidth) {
    var svg = document.createElementNS(SVG_NS, 'svg')
    svg.setAttribute('viewBox', '0 0 24 24')
    svg.setAttribute('fill', 'none')
    svg.setAttribute('stroke', 'currentColor')
    svg.setAttribute('stroke-width', strokeWidth)
    svg.setAttribute('stroke-linecap', 'round')
    svg.setAttribute('stroke-linejoin', 'round')
    svg.setAttribute('aria-hidden', 'true')
    var path = document.createElementNS(SVG_NS, 'path')
    path.setAttribute('d', pathData)
    svg.appendChild(path)
    return svg
  }

  function mount() {
    var host = document.createElement('div')
    host.id = config.id
    var root = host.attachShadow({ mode: 'open' })
    var side = config.position === 'bottom_left' ? 'left' : 'right'
    var label = config.text || ''
    var iconOnly = label === ''

    var style = document.createElement('style')
    style.textContent =
      ':host{all:initial}' +
      '.wrap{position:fixed;bottom:20px;' +
      side +
      ':20px;z-index:2147483000;font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}' +
      '.button{display:inline-flex;align-items:center;gap:8px;border:0;cursor:pointer;' +
      'background:' +
      config.color +
      ';color:' +
      config.textColor +
      ';font:600 14px/1 inherit;height:48px;padding:0 18px;border-radius:24px;' +
      'box-shadow:0 4px 16px rgba(0,0,0,.25)}' +
      '.button--icon{width:56px;height:56px;padding:0;justify-content:center;border-radius:50%}' +
      '.button svg{width:22px;height:22px;flex:none}' +
      '.chevron{transition:transform .2s}' +
      '.open .chevron{transform:rotate(180deg)}' +
      '.panel{display:none;position:absolute;bottom:64px;' +
      side +
      ':0;width:400px;height:620px;max-width:calc(100vw - 40px);' +
      'max-height:calc(100vh - 100px);background:#fff;border-radius:12px;overflow:hidden;' +
      'box-shadow:0 8px 32px rgba(0,0,0,.3)}' +
      '.open .panel{display:block}' +
      '.panel iframe{width:100%;height:100%;border:0}' +
      '@media (max-width:600px){.open .panel{position:fixed;inset:0;width:100vw;height:100vh;' +
      'max-width:none;max-height:none;border-radius:0}.open .button{display:none}}' +
      '@media (prefers-reduced-motion:reduce){.chevron{transition:none}}'

    var wrap = document.createElement('div')
    wrap.className = 'wrap'

    var panel = document.createElement('div')
    panel.className = 'panel'
    panel.id = config.id + '-panel'
    panel.setAttribute('role', 'dialog')
    panel.setAttribute('aria-label', config.title)

    var button = document.createElement('button')
    button.type = 'button'
    button.className = 'button' + (iconOnly ? ' button--icon' : '')
    button.setAttribute('aria-expanded', 'false')
    button.setAttribute('aria-controls', panel.id)
    if (iconOnly) {
      button.setAttribute('aria-label', config.title)
    }
    button.appendChild(
      svgIcon(
        'M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z',
        '2'
      )
    )
    if (!iconOnly) {
      var text = document.createElement('span')
      text.textContent = label
      button.appendChild(text)
      var chevron = document.createElement('span')
      chevron.className = 'chevron'
      chevron.appendChild(svgIcon('M6 15l6-6 6 6', '2.5'))
      button.appendChild(chevron)
    }

    var frame = null
    function ensureFrame() {
      if (frame) {
        return
      }
      frame = document.createElement('iframe')
      frame.setAttribute('allow', 'clipboard-write')
      frame.title = config.title
      frame.src = config.chatUrl
      panel.appendChild(frame)
    }
    function isOpen() {
      return wrap.classList.contains('open')
    }
    function setOpen(shouldOpen) {
      if (shouldOpen) {
        ensureFrame()
      }
      wrap.classList.toggle('open', shouldOpen)
      button.setAttribute('aria-expanded', String(shouldOpen))
    }

    button.addEventListener('click', function () {
      setOpen(!isOpen())
    })
    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape' && isOpen()) {
        setOpen(false)
        button.focus()
      }
    })
    window.addEventListener('message', function (event) {
      if (
        event.data === CLOSE_MESSAGE &&
        frame &&
        event.source === frame.contentWindow &&
        event.origin === chatOrigin
      ) {
        setOpen(false)
      }
    })

    wrap.appendChild(panel)
    wrap.appendChild(button)
    root.appendChild(style)
    root.appendChild(wrap)
    document.body.appendChild(host)
  }

  if (document.body) {
    mount()
  } else {
    document.addEventListener('DOMContentLoaded', mount)
  }
})()
