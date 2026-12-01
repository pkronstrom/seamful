/// Where items stand.
public protocol Shelf {
    associatedtype Element
    var count: Int { get }
    func item(at index: Int) -> Item
}

/// How big an item is.
public enum Size: String, Codable {
    case small, large
    case custom(Int)
}

/// A shelf that holds slots.
public struct Rack<Element>: Shelf where Element: Codable {
    public var count: Int { 0 }
    public subscript(index: Int) -> Item { Item(name: "") }
    public func item(at index: Int) -> Item { self[index] }

    /// One place on the rack.
    public struct Slot {
        public let row: Int
    }

    public typealias Row = [Slot]
}

/// Says a value and its source.
@freestanding(expression)
public macro stringify<T>(_ value: T) -> (T, String) = #externalMacro(module: "M", type: "S")
