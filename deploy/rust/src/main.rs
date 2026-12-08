/// Host maintenance for Banira's Docker Compose deployment.
#[derive(clap::Parser)]
#[command(version)]
struct Cli {}

fn main() {
    use clap::Parser;

    Cli::parse();
}
