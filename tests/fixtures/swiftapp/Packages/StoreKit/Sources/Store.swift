/// Keeps the items.

import Foundation

/// Keeps the items in a database.
public final class Store {
    let url: URL
    let db = Database()

    public init(path: String) {
        url = URL(fileURLWithPath: path)
    }

    /// Adds an item.
    public func add(_ item: Item) throws {
        let data = Data(item.name.utf8)
        try data.write(to: url)
        try db.execute("INSERT INTO items (name) VALUES (?)")
    }
}

struct Database {
    func execute(_ sql: String) throws {}
}
