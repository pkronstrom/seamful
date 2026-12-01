/// One thing for sale.
public struct Item: Codable {
    public let name: String

    public init(name: String) {
        self.name = name
    }
}

public extension String {
    func shouted() -> String { uppercased() }
}
