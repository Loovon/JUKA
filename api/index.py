"""
Vercel serverless entry point.
Imports the Django WSGI application so Vercel can route all requests through it.
"""
from JUKA.wsgi import application

# Vercel looks for a variable named `app` or `application` at module level.
app = application
