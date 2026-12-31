use clap::Parser;
use updown_core::clock::now_ms;
use updown_maker_sim::cli::{Args, Command, StatsArgs};
use updown_maker_sim::{listing, live, replay, stats};

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    let mut args = Args::parse();
    match args.command.take() {
        Some(Command::Stats(args)) => print_stats(args),
        Some(Command::Replay(args)) => {
            print!("{}", replay::run(&args)?);
            Ok(())
        }
        None if args.list => {
            print!("{}", listing::list());
            Ok(())
        }
        None => live::run(args).await,
    }
}

fn print_stats(args: StatsArgs) -> anyhow::Result<()> {
    let folder = args
        .folder
        .or_else(|| stats::latest(&args.runs_dir))
        .ok_or_else(|| anyhow::anyhow!("no run found in {}", args.runs_dir.display()))?;
    print!("{}", stats::report(&folder, now_ms())?);
    Ok(())
}
