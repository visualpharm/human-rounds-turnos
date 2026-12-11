"""The path of the request being answered, for server renderers that must write
what the browser would write from `location.pathname` (the public listings'
«Otros médicos de la especialidad» link is left out on the page it points to). Bound by
`i18n_middleware.I18nMiddleware`, read with `current()`; '' outside a request."""
import contextvars

_PATH = contextvars.ContextVar("sana_request_path", default="")


def bind(path):
    return _PATH.set(str(path or ""))


def unbind(token):
    _PATH.reset(token)


def current():
    return _PATH.get()
