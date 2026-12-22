use std::io::ErrorKind;
use std::net::TcpListener;
use std::process::Command;

use halacha_source_discovery::{SourceStatus, discover, parse_config};

const CHILD_FLAG: &str = "HALACHA_SOURCE_DISCOVERY_PROXY_TEST_CHILD";

#[test]
fn environment_proxy_cannot_intercept_discovery() {
    if std::env::var_os(CHILD_FLAG).is_some() {
        let config = parse_config(
            r#"
schema_version = 1

[[sources]]
id = "proxy-check"
name = "Proxy check"
kind = "rss"
url = "https://target.invalid/feed.xml"
language = "en"
scope = "isolated network test"
eligibility_rule = "test resolver and proxy isolation"
"#,
        )
        .expect("test source configuration is valid");
        let report = discover(&config).expect("a failed endpoint is returned as a report");
        assert!(matches!(
            report.sources[0].status,
            SourceStatus::NetworkError { .. }
        ));
        return;
    }

    let proxy_listener = TcpListener::bind("127.0.0.1:0").expect("bind sentinel proxy");
    proxy_listener
        .set_nonblocking(true)
        .expect("make sentinel proxy nonblocking");
    let proxy_url = format!("http://{}", proxy_listener.local_addr().unwrap());

    // Run in a child process so proxy variables are set before ureq constructs
    // its default configuration and no unsafe process-wide env mutation is needed.
    let output = Command::new(std::env::current_exe().expect("read test executable path"))
        .args([
            "--exact",
            "environment_proxy_cannot_intercept_discovery",
            "--nocapture",
        ])
        .env(CHILD_FLAG, "1")
        .env("HTTP_PROXY", &proxy_url)
        .env("HTTPS_PROXY", &proxy_url)
        .env("ALL_PROXY", &proxy_url)
        .env("http_proxy", &proxy_url)
        .env("https_proxy", &proxy_url)
        .env("all_proxy", &proxy_url)
        .env("NO_PROXY", "")
        .env("no_proxy", "")
        .output()
        .expect("run child test with proxy environment set");
    assert!(
        output.status.success(),
        "child test failed: stdout={} stderr={}",
        String::from_utf8_lossy(&output.stdout),
        String::from_utf8_lossy(&output.stderr)
    );

    match proxy_listener.accept() {
        Err(error) if error.kind() == ErrorKind::WouldBlock => {}
        Err(error) => panic!("proxy listener failed: {error}"),
        Ok((_stream, address)) => panic!("discovery contacted the environment proxy at {address}"),
    }
}
