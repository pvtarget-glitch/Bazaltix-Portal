'use strict'
const session = document.querySelector('meta[name=session]')
try {
  sessionStorage.setItem(session.dataset.key, session.content)
  session.remove()
  location.replace('/'+(/^#(activity|site|document|template)=[a-f0-9.]{1,40}$/.test(location.hash)?location.hash:''))
} catch {
  session.remove()
  document.body.textContent = 'Для входа разрешите хранение данных этой вкладки.'
}
