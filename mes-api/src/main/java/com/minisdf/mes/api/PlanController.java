package com.minisdf.mes.api;

import com.minisdf.mes.service.ProductionService;
import com.minisdf.mes.service.PlanRecord;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import java.time.LocalDate;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

/** 생산 계획 (spec §6 REST API). 조회(GET)는 조회 API PR에서. */
@RestController
@RequestMapping("/api/plans")
public class PlanController {

    public record CreatePlan(@NotNull LocalDate planDate, @NotBlank String vehicleModel,
            @NotNull @Min(1) Integer quantity) {
    }

    private final ProductionService service;

    public PlanController(ProductionService service) {
        this.service = service;
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public PlanRecord create(@Valid @RequestBody CreatePlan req) {
        return service.createPlan(req.planDate(), req.vehicleModel(), req.quantity());
    }
}
