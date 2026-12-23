use std::{
    io::{Read, Write},
    net::{TcpStream, ToSocketAddrs},
    process::Child,
    thread,
    time::{Duration, Instant},
};

use crate::desktop_config::{BACKEND_PORT, SHUTDOWN_PREPARE_TIMEOUT};

const MAX_HTTP_HEADER_BYTES: usize = 16 * 1024;

pub(crate) fn is_port_ready(port: u16) -> bool {
    let addr = ("127.0.0.1", port)
        .to_socket_addrs()
        .ok()
        .and_then(|mut addrs| addrs.next());
    let Some(addr) = addr else {
        return false;
    };
    TcpStream::connect_timeout(&addr, Duration::from_millis(250)).is_ok()
}

pub(crate) fn wait_for_port_child(
    port: u16,
    timeout: Duration,
    child: &mut Child,
    name: &str,
) -> Result<(), String> {
    let start = Instant::now();
    while start.elapsed() < timeout {
        if let Ok(Some(status)) = child.try_wait() {
            return Err(format!("{name} exited before it became ready: {status}"));
        }
        if is_port_ready(port) {
            return Ok(());
        }
        thread::sleep(Duration::from_millis(300));
    }
    Err(format!("{name} did not become ready on 127.0.0.1:{port}"))
}

fn is_http_status_ready(port: u16) -> bool {
    let addr = ("127.0.0.1", port)
        .to_socket_addrs()
        .ok()
        .and_then(|mut addrs| addrs.next());
    let Some(addr) = addr else {
        return false;
    };
    let Ok(mut stream) = TcpStream::connect_timeout(&addr, Duration::from_millis(500)) else {
        return false;
    };
    let _ = stream.set_write_timeout(Some(Duration::from_secs(1)));
    let _ = stream.set_read_timeout(Some(Duration::from_secs(1)));
    if stream
        .write_all(b"GET /api/status HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
        .is_err()
    {
        return false;
    }
    let mut buffer = [0_u8; 64];
    let Ok(size) = stream.read(&mut buffer) else {
        return false;
    };
    let head = String::from_utf8_lossy(&buffer[..size]);
    head.contains(" 200 ")
}

pub(crate) fn post_shutdown_prepare() -> Result<(), String> {
    post_shutdown_prepare_at(BACKEND_PORT, SHUTDOWN_PREPARE_TIMEOUT)
}

fn post_shutdown_prepare_at(port: u16, response_timeout: Duration) -> Result<(), String> {
    let addr = ("127.0.0.1", port)
        .to_socket_addrs()
        .map_err(|err| format!("failed to resolve backend shutdown address: {err}"))?
        .next()
        .ok_or_else(|| "backend shutdown address did not resolve".to_string())?;
    let connect_timeout = response_timeout
        .min(Duration::from_millis(500))
        .max(Duration::from_millis(1));
    let mut stream = TcpStream::connect_timeout(&addr, connect_timeout)
        .map_err(|err| format!("failed to connect to shutdown prepare endpoint: {err}"))?;
    stream
        .set_write_timeout(Some(Duration::from_secs(2)))
        .map_err(|err| format!("failed to set shutdown prepare write timeout: {err}"))?;
    stream
        .write_all(
        b"POST /api/shutdown/prepare HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",
    )
        .map_err(|err| format!("failed to send shutdown prepare request: {err}"))?;

    let started = Instant::now();
    let mut response = Vec::with_capacity(512);
    loop {
        let remaining = response_timeout.saturating_sub(started.elapsed());
        if remaining.is_zero() {
            return Err(format!(
                "shutdown prepare response timed out after {:?}",
                response_timeout
            ));
        }
        stream
            .set_read_timeout(Some(remaining))
            .map_err(|err| format!("failed to set shutdown prepare read timeout: {err}"))?;
        let mut chunk = [0_u8; 512];
        match stream.read(&mut chunk) {
            Ok(0) => break,
            Ok(size) => {
                response.extend_from_slice(&chunk[..size]);
                if response.len() > MAX_HTTP_HEADER_BYTES {
                    return Err("shutdown prepare response headers exceeded 16 KiB".to_string());
                }
                if response.windows(4).any(|window| window == b"\r\n\r\n") {
                    break;
                }
            }
            Err(err)
                if matches!(
                    err.kind(),
                    std::io::ErrorKind::TimedOut | std::io::ErrorKind::WouldBlock
                ) =>
            {
                return Err(format!(
                    "shutdown prepare response timed out after {:?}",
                    response_timeout
                ));
            }
            Err(err) => return Err(format!("failed to read shutdown prepare response: {err}")),
        }
    }

    let header_end = response
        .windows(4)
        .position(|window| window == b"\r\n\r\n")
        .ok_or_else(|| {
            "shutdown prepare endpoint closed without complete HTTP headers".to_string()
        })?;
    let headers = std::str::from_utf8(&response[..header_end])
        .map_err(|err| format!("shutdown prepare response headers were not UTF-8/ASCII: {err}"))?;
    let status_line = headers
        .lines()
        .next()
        .ok_or_else(|| "shutdown prepare response had no status line".to_string())?;
    let mut status_parts = status_line.split_whitespace();
    let protocol = status_parts.next().unwrap_or_default();
    let status = status_parts.next().unwrap_or_default();
    if !protocol.starts_with("HTTP/") || status != "200" {
        return Err(format!(
            "shutdown prepare endpoint returned unexpected status: {status_line}"
        ));
    }
    Ok(())
}

pub(crate) fn wait_for_http_status_child(
    timeout: Duration,
    child: &mut Child,
) -> Result<(), String> {
    let start = Instant::now();
    while start.elapsed() < timeout {
        if let Ok(Some(status)) = child.try_wait() {
            return Err(format!(
                "ArchiveSystem API exited before it became ready: {status}"
            ));
        }
        if is_http_status_ready(BACKEND_PORT) {
            return Ok(());
        }
        thread::sleep(Duration::from_millis(500));
    }
    Err(format!(
        "ArchiveSystem API did not become ready at http://127.0.0.1:{BACKEND_PORT}/api/status"
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{net::TcpListener, thread::JoinHandle};

    fn shutdown_response_server(
        response_delay: Duration,
        response: &'static [u8],
    ) -> (u16, JoinHandle<()>) {
        let listener = TcpListener::bind(("127.0.0.1", 0)).expect("bind shutdown test server");
        let port = listener.local_addr().expect("test server address").port();
        let handle = thread::spawn(move || {
            let (mut stream, _) = listener.accept().expect("accept shutdown request");
            stream
                .set_read_timeout(Some(Duration::from_secs(2)))
                .expect("set test read timeout");
            let mut request = Vec::new();
            loop {
                let mut chunk = [0_u8; 256];
                let size = stream.read(&mut chunk).expect("read shutdown request");
                if size == 0 {
                    break;
                }
                request.extend_from_slice(&chunk[..size]);
                if request.windows(4).any(|window| window == b"\r\n\r\n") {
                    break;
                }
            }
            assert!(request.starts_with(b"POST /api/shutdown/prepare HTTP/1.1\r\n"));
            thread::sleep(response_delay);
            let _ = stream.write_all(response);
        });
        (port, handle)
    }

    #[test]
    fn shutdown_prepare_waits_for_delayed_http_200() {
        let delay = Duration::from_millis(150);
        let (port, server) = shutdown_response_server(
            delay,
            b"HTTP/1.1 200 OK\r\nContent-Length: 11\r\nConnection: close\r\n\r\n{\"ok\":true}",
        );
        let started = Instant::now();
        post_shutdown_prepare_at(port, Duration::from_secs(2)).expect("shutdown prepare succeeds");
        let elapsed = started.elapsed();
        assert!(
            elapsed >= delay,
            "client returned before server response: {elapsed:?}"
        );
        server.join().expect("shutdown test server");
    }

    #[test]
    fn shutdown_prepare_rejects_non_200_response() {
        let (port, server) = shutdown_response_server(
            Duration::ZERO,
            b"HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",
        );
        let error = post_shutdown_prepare_at(port, Duration::from_secs(2))
            .expect_err("non-200 response must fail");
        assert!(error.contains("503 Service Unavailable"), "{error}");
        server.join().expect("shutdown test server");
    }

    #[test]
    fn shutdown_prepare_times_out_without_response() {
        let delay = Duration::from_millis(250);
        let (port, server) = shutdown_response_server(
            delay,
            b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",
        );
        let started = Instant::now();
        let error = post_shutdown_prepare_at(port, Duration::from_millis(50))
            .expect_err("delayed response must time out");
        assert!(error.contains("timed out"), "{error}");
        assert!(
            started.elapsed() < delay,
            "client did not honor response timeout"
        );
        server.join().expect("shutdown test server");
    }
}
