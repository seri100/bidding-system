# Official listing access refusal handling

A read-only listing check can receive an HTTP success status with an access-refusal page. Treat an official refusal as a hold only when the response is from the expected HTTPS listing and includes the recognized refusal text. Keep valid listing and unexpected response handling unchanged.

A hold publishes no listing or dispatch data. Resume at the next normal check and maintain the existing authentication and network controls.

The execution recorder accepts a hold only when a receipt matches the current invocation. A stale receipt cannot convert an error into a hold. Receipt fields contain no response body.

Regression cases cover a normal response, an explicit refusal, the same text from another origin, and missing or stale hold evidence.