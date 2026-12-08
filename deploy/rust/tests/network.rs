use banira_maintenance::manifest::sha256;
use banira_maintenance::network::{download, transport};
use reqwest::blocking::Client;
use std::io::{BufRead, BufReader, Write};
use std::net::TcpListener;
use std::thread;
use std::time::Duration;

#[test]
fn truncated_response_resumes_with_verified_range_and_etag() {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let address = listener.local_addr().unwrap();
    let fixture = b"release-content";
    let server = thread::spawn(move || {
        for attempt in 0..2 {
            let (mut stream, _) = listener.accept().unwrap();
            let mut reader = BufReader::new(&mut stream);
            let mut headers = String::new();
            loop {
                let mut line = String::new();
                reader.read_line(&mut line).unwrap();
                if line == "\r\n" || line.is_empty() {
                    break;
                }
                headers.push_str(&line.to_ascii_lowercase());
            }
            if attempt == 0 {
                stream.write_all(b"HTTP/1.1 200 OK\r\nContent-Length: 15\r\nETag: \"revision-1\"\r\nConnection: close\r\n\r\nrelease-").unwrap();
            } else {
                assert!(headers.contains("range: bytes=8-"), "{headers}");
                assert!(headers.contains("if-range: \"revision-1\""), "{headers}");
                stream.write_all(b"HTTP/1.1 206 Partial Content\r\nContent-Length: 7\r\nContent-Range: bytes 8-14/15\r\nETag: \"revision-1\"\r\nConnection: close\r\n\r\ncontent").unwrap();
            }
        }
    });
    let dir = tempfile::tempdir().unwrap();
    let artifact = dir.path().join("release.tar.gz");
    let client = Client::builder()
        .no_proxy()
        .timeout(Duration::from_secs(2))
        .build()
        .unwrap();
    download(
        &artifact,
        fixture.len() as u64,
        &sha256(fixture.as_slice()).unwrap(),
        |offset, tag| {
            let mut request = client.get(format!("http://{address}/fixture"));
            if let Some(tag) = tag.filter(|_| offset != 0) {
                request = request
                    .header("range", format!("bytes={offset}-"))
                    .header("if-range", tag);
            }
            request.send().map_err(|error| transport(&error))
        },
    )
    .unwrap();
    server.join().unwrap();
    assert_eq!(std::fs::read(&artifact).unwrap(), fixture);
}

#[test]
fn rejected_credentials_and_modified_content_leave_no_trusted_download() {
    for (reply, code) in [
        (
            "HTTP/1.1 401 Unauthorized\r\nConnection: close\r\nContent-Length: 0\r\n\r\n",
            "NETWORK_ACCESS_DENIED",
        ),
        (
            "HTTP/1.1 403 Forbidden\r\nConnection: close\r\nContent-Length: 0\r\n\r\n",
            "NETWORK_ACCESS_DENIED",
        ),
        (
            "HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: 5\r\n\r\nwrong",
            "DOWNLOAD_DIGEST",
        ),
    ] {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let address = listener.local_addr().unwrap();
        let server = thread::spawn(move || {
            let (mut stream, _) = listener.accept().unwrap();
            let mut reader = BufReader::new(&mut stream);
            loop {
                let mut line = String::new();
                if reader.read_line(&mut line).unwrap() == 0 || line == "\r\n" {
                    break;
                }
            }
            stream.write_all(reply.as_bytes()).unwrap();
        });
        let directory = tempfile::tempdir().unwrap();
        let artifact = directory.path().join("release.tar.gz");
        let client = Client::builder()
            .no_proxy()
            .timeout(Duration::from_secs(2))
            .build()
            .unwrap();
        let mut attempts = 0;
        let error = download(
            &artifact,
            5,
            &sha256(b"right".as_slice()).unwrap(),
            |_, _| {
                attempts += 1;
                client
                    .get(format!("http://{address}/fixture"))
                    .send()
                    .map_err(|error| transport(&error))
            },
        )
        .unwrap_err();
        server.join().unwrap();
        assert_eq!(error.code, code);
        assert_eq!(attempts, 1);
        assert_eq!(std::fs::read_dir(directory.path()).unwrap().count(), 0);
    }
}
