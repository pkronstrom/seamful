import AppIntents
import Store

struct AddItemIntent: AppIntent {
    static var title: LocalizedStringResource = "Add an item"

    func perform() async throws -> some IntentResult {
        try Store(path: "shop.db").add(Item(name: "thing"))
        return .result()
    }
}

struct ShopShortcuts: AppShortcutsProvider {
    static var appShortcuts: [AppShortcut] {
        AppShortcut(intent: AddItemIntent(), phrases: ["Add to \(.applicationName)"])
    }
}
