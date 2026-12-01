import ArgumentParser
import Store
import Web

struct Shop: ParsableCommand {
    func run() {
        _ = serve(store: Store(path: "shop.db"))
    }
}

Shop.main()
