A start that fails building the routes or the middleware is logged and shuts the
project down. At a shutdown the WebSockets the server cancelled close before their
project does, up to 5 seconds.
