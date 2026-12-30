use clap::Parser;
use updown_maker_sim::cli::Args;
use updown_maker_sim::{live, strategy};

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    let args = Args::parse();
    if args.list {
        for strategy in strategy::all() {
            let about = strategy.about();
            println!("{:<16} {}: {}", about.id, about.name, about.text);
        }
        return Ok(());
    }
    live::run(args).await
}
