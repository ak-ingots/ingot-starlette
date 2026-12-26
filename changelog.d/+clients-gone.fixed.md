A client gone is no fault of the server: a WebSocket ends with no error in the log,
a request whose body it did not send whole is logged at `INFO`, by the new
`ClientGoneStarletteErrorPolicy`, the slot `client_gone` of the errors.
