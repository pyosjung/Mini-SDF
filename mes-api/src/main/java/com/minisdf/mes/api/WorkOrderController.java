package com.minisdf.mes.api;

import com.minisdf.mes.service.ProductionService;
import com.minisdf.mes.service.WorkOrderRecord;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

/** 작업지시 생성·하달·취소 (spec §6 REST API). 조회와 실적 집계는 조회 API PR에서. */
@RestController
@RequestMapping("/api/work-orders")
public class WorkOrderController {

    public record CreateWorkOrder(@NotNull Long planId, @NotNull @Min(1) Integer quantity) {
    }

    private final ProductionService service;

    public WorkOrderController(ProductionService service) {
        this.service = service;
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public WorkOrderRecord create(@Valid @RequestBody CreateWorkOrder req) {
        return service.createWorkOrder(req.planId(), req.quantity());
    }

    /** 하달: 수량만큼 차를 투입 대기로 만들고 투입 순서를 다시 발행한다. PLANNED가 아니면 409. */
    @PostMapping("/{id}/release")
    public WorkOrderRecord release(@PathVariable long id) {
        return service.release(id);
    }

    /** 취소: 투입 대기 차만 취소한다. 이미 끝났으면 409. */
    @PostMapping("/{id}/cancel")
    public WorkOrderRecord cancel(@PathVariable long id) {
        return service.cancel(id);
    }
}
