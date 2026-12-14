       IDENTIFICATION DIVISION.
       PROGRAM-ID. CICSDEMO.
      * For the EXEC CICS preprocessor (stage 5): a HANDLE CONDITION
      * with paragraph names, DFHRESP, a command with RESP, and no
      * LINKAGE SECTION.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-RESP          PIC S9(8) COMP.
       01  WS-REC           PIC X(10).
       01  WS-KEY           PIC X(4) VALUE 'K001'.
       PROCEDURE DIVISION.
       MAIN-PARA.
           EXEC CICS HANDLE CONDITION
                NOTFND(NOT-FOUND-PARA)
                ERROR(ERROR-PARA)
           END-EXEC
           EXEC CICS READ
                DATASET('DEMOFILE')
                INTO(WS-REC)
                RIDFLD(WS-KEY)
           END-EXEC
           DISPLAY 'READ ' WS-REC
           EXEC CICS READ DATASET('DEMOFILE') INTO(WS-REC)
                RIDFLD(WS-KEY) RESP(WS-RESP)
           END-EXEC
           IF WS-RESP = DFHRESP(NOTFND)
               DISPLAY 'RESP SAYS NOT FOUND'
           END-IF
           EXEC CICS RETURN END-EXEC.
       NOT-FOUND-PARA.
           DISPLAY 'HANDLED NOT FOUND'
           EXEC CICS RETURN END-EXEC.
       ERROR-PARA.
           DISPLAY 'HANDLED ERROR'
           EXEC CICS RETURN END-EXEC.
