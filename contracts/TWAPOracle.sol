// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

interface ISpotPrice {
    function spotPrice0() external view returns (uint256);
}

/// A simple time-weighted average price (TWAP) oracle for the AMM.
///
/// A keeper calls `update()` regularly; each call records the current AMM spot price and
/// its timestamp. `price()` returns the time-weighted average over the last `window`
/// seconds, so a price that is pushed down for one block has only a small effect:
///
///   TWAP = sum(price_i * duration_i) / sum(duration_i)
///
/// This is the defense used in Task 2.3B: the spot oracle reacts to a single large trade
/// immediately, the TWAP only after the manipulation has persisted for a meaningful part
/// of the window. The trade-off is that the TWAP also lags a genuine crash.
contract TWAPOracle {
    ISpotPrice public immutable pool;
    address public reporter;
    uint256 public immutable window;

    // 256 observations is enough for a 30 s window at one update per block (2 s).
    uint256 public constant MAX_OBSERVATIONS = 256;

    struct Observation {
        uint256 timestamp;
        uint256 price;
    }

    Observation[] private observations;
    uint256 private start; // index of the oldest observation once the ring is full
    uint256 public count;

    event PriceUpdated(uint256 price, uint256 at);

    constructor(address pool_, uint256 initialPrice, uint256 window_) {
        require(pool_ != address(0), "pool");
        require(window_ > 0, "window");
        require(initialPrice > 0, "price");
        pool = ISpotPrice(pool_);
        reporter = msg.sender;
        window = window_;
        observations.push(Observation(block.timestamp, initialPrice));
        count = 1;
    }

    /// Record the current AMM spot price. Only the keeper (the deployer here) can update.
    function update() external {
        require(msg.sender == reporter, "only reporter");
        uint256 p = pool.spotPrice0();
        _push(block.timestamp, p);
        emit PriceUpdated(p, block.timestamp);
    }

    function _push(uint256 t, uint256 p) internal {
        if (count < MAX_OBSERVATIONS) {
            observations.push(Observation(t, p));
            count++;
        } else {
            observations[start] = Observation(t, p);
            start = (start + 1) % MAX_OBSERVATIONS;
        }
    }

    /// Time-weighted average over [now - window, now]. Each observation's price holds until
    /// the next observation; the newest observation holds until `now`.
    function price() external view returns (uint256) {
        uint256 n = count;
        if (n == 0) return 0;
        uint256 now_ = block.timestamp;
        uint256 cutoff = now_ > window ? now_ - window : 0;
        uint256 weighted;
        uint256 total;
        for (uint256 k = 0; k < n; k++) {
            uint256 i = (start + k) % n;
            uint256 t = observations[i].timestamp;
            uint256 p = observations[i].price;
            uint256 nextT = k + 1 < n ? observations[(start + k + 1) % n].timestamp : now_;
            if (nextT <= cutoff) continue;
            uint256 a = t > cutoff ? t : cutoff;
            uint256 b = nextT < now_ ? nextT : now_;
            if (b > a) {
                weighted += p * (b - a);
                total += b - a;
            }
        }
        if (total == 0) return observations[start].price; // window is entirely before the first observation
        return weighted / total;
    }
}
