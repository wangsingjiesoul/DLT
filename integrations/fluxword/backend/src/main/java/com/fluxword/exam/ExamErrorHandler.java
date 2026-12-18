package com.fluxword.exam;

import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;

// Forwarding to /error would re-enter the authentication filter and mask a 400 or 409.
@RestControllerAdvice(basePackageClasses = FluxExamController.class)
public class ExamErrorHandler {
    @ExceptionHandler(ResponseStatusException.class)
    public ResponseEntity<Void> status(ResponseStatusException error) {
        return ResponseEntity.status(error.getStatusCode()).build();
    }

    @ExceptionHandler({HttpMessageNotReadableException.class, java.time.DateTimeException.class,
                       MethodArgumentTypeMismatchException.class})
    public ResponseEntity<Void> invalid() {
        return ResponseEntity.badRequest().build();
    }
}
