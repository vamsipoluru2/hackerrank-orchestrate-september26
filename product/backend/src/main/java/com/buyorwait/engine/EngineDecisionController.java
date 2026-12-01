package com.buyorwait.engine;

import com.buyorwait.finance.FinancialFactsRequests.SnapshotInput;
import com.buyorwait.finance.PageView;
import java.util.Set;
import org.springframework.data.domain.Sort;
import jakarta.validation.Valid;
import java.util.List;
import java.util.UUID;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/engine-decisions")
public class EngineDecisionController {
    private final EngineDecisionService service;
    public EngineDecisionController(EngineDecisionService service) { this.service = service; }
    @PostMapping
    ResponseEntity<EngineDecisionService.Evaluation> evaluate(Authentication auth, @Valid @RequestBody SnapshotInput input) {
        var result = service.evaluate(auth, input);
        int status = "completed".equals(result.outcome()) ? 201 : "invalid_input".equals(result.outcome()) ? 400 : 422;
        return ResponseEntity.status(status).header("Cache-Control", "no-store").body(result);
    }
    @GetMapping
    ResponseEntity<List<EngineDecisionService.Summary>> history(Authentication auth) {
        return ResponseEntity.ok().header("Cache-Control", "no-store").body(service.history(auth));
    }
    @GetMapping("/page")
    ResponseEntity<PageView<EngineDecisionService.Summary>> historyPage(Authentication auth,
            @RequestParam(defaultValue = "0") int page, @RequestParam(defaultValue = "10") int size,
            @RequestParam(defaultValue = "") String q, @RequestParam(defaultValue = "") String status) {
        PageView.require(Set.of("", "affordable_now", "affordable_later", "not_affordable").contains(status),
                "Unsupported affordability filter.");
        var result = service.historyPage(auth, PageView.search(q), status, PageView.request(page, size, 10, Sort.unsorted()));
        return ResponseEntity.ok().header("Cache-Control", "no-store").body(result);
    }

    @GetMapping("/{id}")
    ResponseEntity<EngineDecisionService.Detail> detail(Authentication auth, @PathVariable UUID id) {
        return ResponseEntity.ok().header("Cache-Control", "no-store").body(service.find(auth, id));
    }
}
