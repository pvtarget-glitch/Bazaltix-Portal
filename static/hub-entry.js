'use strict'
const session = document.querySelector('meta[name=session]')
try {
  sessionStorage.setItem(session.dataset.key, session.content)
  session.remove()
  location.replace('/')
} catch {
  session.remove()
  document.body.textContent = 'Для входа разрешите хранение данных этой вкладки.'
}
